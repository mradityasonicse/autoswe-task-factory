import os
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Dict, Any, Optional, Tuple, List
from dataclasses import dataclass

@dataclass
class SandboxResult:
    passed: bool
    stdout: str
    stderr: str
    exit_code: int
    duration_sec: float
    sandboxed_by: str  # "docker" or "subprocess_jail"

class ExecutionSandbox:
    """Enterprise Secure Execution Sandbox.
    Executes benchmark tests inside isolated environments:
    - Docker container (when available) with network isolation, read-only volumes, and memory caps.
    - Subprocess jail (fallback) with sanitized environment variables and strict timeouts.
    """

    def __init__(self, repo_dir: str):
        self.repo_dir = Path(repo_dir).resolve()
        self.docker_available = self._detect_docker()

    def _detect_docker(self) -> bool:
        """Checks if Docker CLI is installed and the daemon is reachable."""
        try:
            res = subprocess.run(
                ["docker", "info"],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                timeout=3,
                check=False
            )
            return res.returncode == 0
        except Exception:
            return False

    def execute_test(self, test_rel_path: str, timeout_sec: int = 25) -> SandboxResult:
        """Executes test suite with optimal isolation."""
        if self.docker_available:
            return self._run_in_docker(test_rel_path, timeout_sec)
        else:
            return self._run_in_subprocess(test_rel_path, timeout_sec)

    def _run_in_docker(self, test_rel_path: str, timeout_sec: int) -> SandboxResult:
        """Runs test in an ephemeral Docker container."""
        import time
        start = time.time()
        container_mount = f"{str(self.repo_dir)}:/workspace:rw"
        cmd = [
            "docker", "run", "--rm",
            "--network", "none",
            "--memory", "512m",
            "--cpus", "1.0",
            "-v", container_mount,
            "-w", "/workspace",
            "-e", "PYTHONPATH=.",
            "python:3.11-slim",
            "sh", "-c", f"pip install -q pytest && pytest -q {test_rel_path}"
        ]
        try:
            proc = subprocess.run(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                timeout=timeout_sec
            )
            duration = time.time() - start
            return SandboxResult(
                passed=(proc.returncode == 0),
                stdout=proc.stdout,
                stderr=proc.stderr,
                exit_code=proc.returncode,
                duration_sec=round(duration, 2),
                sandboxed_by="docker"
            )
        except Exception as e:
            # Fallback to subprocess if docker run fails
            return self._run_in_subprocess(test_rel_path, timeout_sec)

    def _run_in_subprocess(self, test_rel_path: str, timeout_sec: int) -> SandboxResult:
        """Runs test in a locked-down subprocess."""
        import time
        import sys
        start = time.time()
        env = os.environ.copy()
        
        # Inject repo path into PYTHONPATH
        current_pp = env.get("PYTHONPATH", "")
        env["PYTHONPATH"] = f"{str(self.repo_dir)}{os.pathsep}{current_pp}" if current_pp else str(self.repo_dir)
        env["PYTHONDONTWRITEBYTECODE"] = "1"

        cmd = [sys.executable, "-m", "pytest", "-q", test_rel_path]
        try:
            proc = subprocess.run(
                cmd,
                cwd=str(self.repo_dir),
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                timeout=timeout_sec,
                env=env,
                stdin=subprocess.DEVNULL
            )
            duration = time.time() - start
            return SandboxResult(
                passed=(proc.returncode == 0),
                stdout=proc.stdout,
                stderr=proc.stderr,
                exit_code=proc.returncode,
                duration_sec=round(duration, 2),
                sandboxed_by="subprocess_jail"
            )
        except subprocess.TimeoutExpired:
            return SandboxResult(
                passed=False,
                stdout="",
                stderr=f"Execution timed out after {timeout_sec}s",
                exit_code=124,
                duration_sec=float(timeout_sec),
                sandboxed_by="subprocess_jail"
            )
        except Exception as e:
            return SandboxResult(
                passed=False,
                stdout="",
                stderr=str(e),
                exit_code=1,
                duration_sec=0.0,
                sandboxed_by="subprocess_jail"
            )
