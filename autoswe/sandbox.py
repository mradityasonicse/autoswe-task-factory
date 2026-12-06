import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional

from .env_detector import EnvironmentDetector
from .observability import bound_text, redact_secrets

# Strict environment variable allowlist — never leak API keys, cloud creds, or tokens into untrusted repo code!
SAFE_ENV_ALLOWLIST = {
    "PATH",
    "SYSTEMROOT",
    "WINDIR",
    "COMSPEC",
    "PATHEXT",
    "TEMP",
    "TMP",
    "HOME",
    "USERPROFILE",
    "LANG",
    "LC_ALL",
    "PYTHONIOENCODING",
}


@dataclass
class SandboxResult:
    passed: bool
    stdout: str
    stderr: str
    exit_code: int
    duration_sec: float
    sandboxed_by: str  # "docker" or "subprocess_jail"
    timed_out: bool = False


def build_sanitized_env(workspace_dir: Path, extra_pythonpaths: Optional[List[str]] = None) -> Dict[str, str]:
    """Constructs a minimal, secret-free environment for untrusted repository execution."""
    env: Dict[str, str] = {}
    for k in SAFE_ENV_ALLOWLIST:
        val = os.environ.get(k)
        if val is not None:
            env[k] = val

    roots = [str(workspace_dir)]
    for sub in ("src", "app"):
        cand = workspace_dir / sub
        if cand.is_dir():
            roots.append(str(cand))
    if extra_pythonpaths:
        roots.extend(extra_pythonpaths)

    env["PYTHONPATH"] = os.pathsep.join(roots)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env["PYTHONNOUSERSITE"] = "1"
    env["AUTOSWE_SANDBOX"] = "1"
    return env


def _kill_process_tree(proc: subprocess.Popen) -> None:
    """Terminates a subprocess and all its children cleanly on timeout or cancellation."""
    try:
        if os.name == "nt":
            subprocess.run(
                ["taskkill", "/F", "/T", "/PID", str(proc.pid)],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                stdin=subprocess.DEVNULL,
                timeout=5,
                check=False,
            )
        else:
            os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
    except Exception:
        try:
            proc.kill()
        except Exception:
            pass


class ExecutionSandbox:
    """Hardened Execution Sandbox.
    Executes benchmark/validation tests in disposable workspaces inside:
    - Hardened Docker container (when available): non-root, --network=none, --read-only,
      --cap-drop=ALL, --security-opt=no-new-privileges, --pids-limit=64, memory/CPU quotas.
    - Process-isolated subprocess jail (fallback): sanitized minimal env (no secrets),
      process-tree kill on timeout, bounded & secret-redacted output logs.
    """

    def __init__(self, repo_dir: str, prefer_docker: bool = True):
        self.repo_dir = Path(repo_dir).resolve()
        self.prefer_docker = prefer_docker
        self.docker_available = self._detect_docker() if prefer_docker else False

    def _detect_docker(self) -> bool:
        try:
            res = subprocess.run(
                ["docker", "info"],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                stdin=subprocess.DEVNULL,
                timeout=3,
                check=False,
            )
            return res.returncode == 0
        except Exception:
            return False

    def create_disposable_workspace(self) -> tempfile.TemporaryDirectory:
        """Creates a fresh disposable copy of repo_dir for single-stage isolated execution."""
        tmp = tempfile.TemporaryDirectory(prefix="autoswe_stage_")
        dest = Path(tmp.name) / "repo"
        shutil.copytree(
            self.repo_dir,
            dest,
            symlinks=False,
            ignore=shutil.ignore_patterns("__pycache__", ".pytest_cache", ".venv", "venv"),
        )
        EnvironmentDetector.ensure_test_harness(dest)
        return tmp

    def execute_test(
        self,
        test_rel_path: str = "",
        timeout_sec: int = 25,
        workspace_dir: Optional[Path] = None,
        extra_args: Optional[List[str]] = None,
    ) -> SandboxResult:
        """Executes pytest inside an isolated container or subprocess jail."""
        target_ws = Path(workspace_dir).resolve() if workspace_dir else self.repo_dir
        if self.docker_available:
            return self._run_in_docker(test_rel_path, timeout_sec, target_ws, extra_args=extra_args)
        return self._run_in_subprocess(test_rel_path, timeout_sec, target_ws, extra_args=extra_args)

    def _run_in_docker(
        self,
        test_rel_path: str,
        timeout_sec: int,
        target_ws: Path,
        extra_args: Optional[List[str]] = None,
    ) -> SandboxResult:
        start = time.time()
        test_targets = extra_args if extra_args else ([test_rel_path] if test_rel_path else [])
        pytest_args = " ".join(test_targets)
        container_mount = f"{str(target_ws)}:/workspace:ro"
        cmd = [
            "docker",
            "run",
            "--rm",
            "--network",
            "none",
            "--read-only",
            "--tmpfs",
            "/tmp:rw,noexec,nosuid,size=128m",
            "--cap-drop=ALL",
            "--security-opt=no-new-privileges",
            "--pids-limit=64",
            "--memory",
            "512m",
            "--cpus",
            "1.0",
            "--user",
            "1000:1000",
            "-v",
            container_mount,
            "-w",
            "/workspace",
            "-e",
            "PYTHONPATH=/workspace:/workspace/src:/workspace/app",
            "-e",
            "PYTHONDONTWRITEBYTECODE=1",
            "-e",
            "PYTEST_CACHE_DIR=/tmp/.pytest_cache",
            "python:3.11-slim",
            "sh",
            "-c",
            f"python -m pytest -q -o cache_dir=/tmp/.pytest_cache {pytest_args}".strip(),
        ]
        try:
            proc = subprocess.run(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                stdin=subprocess.DEVNULL,
                text=True,
                timeout=timeout_sec,
            )
            duration = time.time() - start
            return SandboxResult(
                passed=(proc.returncode == 0),
                stdout=bound_text(redact_secrets(proc.stdout)),
                stderr=bound_text(redact_secrets(proc.stderr)),
                exit_code=proc.returncode,
                duration_sec=round(duration, 3),
                sandboxed_by="docker",
            )
        except subprocess.TimeoutExpired:
            return SandboxResult(
                passed=False,
                stdout="",
                stderr=f"Execution timed out in Docker sandbox after {timeout_sec}s",
                exit_code=124,
                duration_sec=float(timeout_sec),
                sandboxed_by="docker",
                timed_out=True,
            )
        except Exception:
            return self._run_in_subprocess(test_rel_path, timeout_sec, target_ws, extra_args=extra_args)

    def _run_in_subprocess(
        self,
        test_rel_path: str,
        timeout_sec: int,
        target_ws: Path,
        extra_args: Optional[List[str]] = None,
    ) -> SandboxResult:
        start = time.time()
        env = build_sanitized_env(target_ws)
        cmd = [sys.executable, "-m", "pytest", "-q"]
        if extra_args:
            cmd.extend(extra_args)
        elif test_rel_path:
            cmd.extend(test_rel_path.split())

        popen_kwargs: Dict[str, object] = {
            "cwd": str(target_ws),
            "stdout": subprocess.PIPE,
            "stderr": subprocess.PIPE,
            "stdin": subprocess.DEVNULL,
            "text": True,
            "env": env,
        }
        if os.name == "nt":
            popen_kwargs["creationflags"] = subprocess.CREATE_NEW_PROCESS_GROUP
        else:
            popen_kwargs["start_new_session"] = True

        proc: Optional[subprocess.Popen] = None
        try:
            proc = subprocess.Popen(cmd, **popen_kwargs)  # type: ignore[arg-type]
            stdout, stderr = proc.communicate(timeout=timeout_sec)
            duration = time.time() - start
            return SandboxResult(
                passed=(proc.returncode == 0),
                stdout=bound_text(redact_secrets(stdout or "")),
                stderr=bound_text(redact_secrets(stderr or "")),
                exit_code=proc.returncode,
                duration_sec=round(duration, 3),
                sandboxed_by="subprocess_jail",
            )
        except subprocess.TimeoutExpired:
            if proc is not None:
                _kill_process_tree(proc)
                try:
                    proc.communicate(timeout=2)
                except Exception:
                    pass
            return SandboxResult(
                passed=False,
                stdout="",
                stderr=f"Execution timed out after {timeout_sec}s (process tree terminated)",
                exit_code=124,
                duration_sec=float(timeout_sec),
                sandboxed_by="subprocess_jail",
                timed_out=True,
            )
        except Exception as e:
            if proc is not None:
                _kill_process_tree(proc)
            return SandboxResult(
                passed=False,
                stdout="",
                stderr=redact_secrets(str(e)),
                exit_code=1,
                duration_sec=round(time.time() - start, 3),
                sandboxed_by="subprocess_jail",
            )
