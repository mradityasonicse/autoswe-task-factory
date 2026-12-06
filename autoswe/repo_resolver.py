import hashlib
import os
import re
import shutil
import subprocess
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Optional, Tuple

from .observability import get_logger, redact_secrets

logger = get_logger("repo_resolver")

MAX_FILES = 25_000
MAX_TOTAL_BYTES = 1024 * 1024 * 1024  # 1 GB
MAX_SINGLE_FILE_BYTES = 250 * 1024 * 1024  # 250 MB
FULL_HASH_THRESHOLD_BYTES = 5 * 1024 * 1024  # 5 MB: hash size metadata for large binary/model weights

_SKIP_DIRS = {".git", "__pycache__", ".pytest_cache", ".mypy_cache", "node_modules", ".venv", "venv"}


class UnsafeRepositoryError(ValueError):
    """Raised when a repository violates symlink, traversal, file-count, or size limits."""


@dataclass(frozen=True)
class ResolvedRepository:
    snapshot_path: Path
    repo_name: str
    source_type: str  # "local" | "git" | "zip"
    sanitized_locator: str
    commit_sha: str
    tree_digest: str
    file_count: int
    byte_size: int
    license_status: str


def redact_locator(locator: str) -> str:
    """Removes embedded credentials from repository URLs before storing or logging."""
    return redact_secrets(locator.strip())


def compute_tree_digest(root_dir: Path) -> Tuple[str, int, int]:
    """Computes a deterministic SHA-256 digest over all relative file paths and contents."""
    root = root_dir.resolve()
    hasher = hashlib.sha256()
    file_count = 0
    total_bytes = 0

    files = []
    for cur_root, dirs, names in os.walk(root, followlinks=False):
        dirs[:] = sorted(d for d in dirs if d not in _SKIP_DIRS)
        for name in sorted(names):
            p = Path(cur_root) / name
            if p.is_symlink():
                raise UnsafeRepositoryError(f"Unsafe symlink detected in repository: {p}")
            rel = p.relative_to(root).as_posix()
            files.append((rel, p))

    for rel, p in sorted(files, key=lambda x: x[0]):
        file_count += 1
        if file_count > MAX_FILES:
            raise UnsafeRepositoryError(f"Repository exceeds maximum file count ({MAX_FILES}).")
        size = p.stat().st_size
        if size > MAX_SINGLE_FILE_BYTES:
            raise UnsafeRepositoryError(f"File '{rel}' exceeds max single file size ({MAX_SINGLE_FILE_BYTES} bytes).")
        total_bytes += size
        if total_bytes > MAX_TOTAL_BYTES:
            raise UnsafeRepositoryError(f"Repository exceeds max total size ({MAX_TOTAL_BYTES} bytes).")
        hasher.update(rel.encode("utf-8"))
        hasher.update(b"\x00")
        if size <= FULL_HASH_THRESHOLD_BYTES:
            hasher.update(p.read_bytes())
        else:
            # Avoid reading large binary blobs (e.g., .onnx/.pt weights) into memory
            hasher.update(f"LARGE_BLOB:{size}".encode("utf-8"))
        hasher.update(b"\n")

    return hasher.hexdigest(), file_count, total_bytes


def detect_license_status(root_dir: Path) -> str:
    for candidate in ("LICENSE", "LICENSE.txt", "LICENSE.md", "COPYING"):
        p = root_dir / candidate
        if p.is_file():
            head = p.read_text(encoding="utf-8", errors="ignore")[:500].lower()
            if "mit license" in head or "permission is hereby granted, free of charge" in head:
                return "MIT"
            if "apache license" in head:
                return "Apache-2.0"
            if "bsd" in head:
                return "BSD"
            if "gnu general public" in head:
                return "GPL"
            return "CUSTOM_DETECTED"
    return "UNKNOWN"


class RepositoryResolver:
    """Enterprise Universal Repository Ingestion Engine.
    Accepts:
    1. GitHub / Git HTTPS URL (cloned cleanly and pinned to HEAD commit SHA)
    2. Local Directory Path (copied to an immutable snapshot without mutating the source directory)
    3. Zip Archive Path (.zip, extracted with zip-slip & decompression bomb guards)
    """

    def __init__(self, workspace_dir: str = "./workspace_repos"):
        self.workspace_dir = Path(workspace_dir).resolve()
        self.workspace_dir.mkdir(parents=True, exist_ok=True)
        self.snapshots_dir = self.workspace_dir / "snapshots"
        self.snapshots_dir.mkdir(parents=True, exist_ok=True)

    def resolve(self, repo_input: str) -> Tuple[Path, str]:
        """Resolves any repo input into an isolated snapshot directory path and repo name."""
        resolved = self.resolve_with_metadata(repo_input)
        return resolved.snapshot_path, resolved.repo_name

    def resolve_with_metadata(self, repo_input: str, revision: Optional[str] = None) -> ResolvedRepository:
        """Resolves repo input into an immutable content-addressed snapshot with provenance metadata."""
        raw = repo_input.strip()
        sanitized = redact_locator(raw)

        if raw.startswith("http://") or raw.startswith("https://") or raw.startswith("git@"):
            return self._clone_git_repo(raw, sanitized, revision=revision)

        if raw.lower().endswith(".zip") and Path(raw).is_file():
            return self._extract_zip(Path(raw).resolve(), sanitized)

        local_path = Path(raw).resolve()
        if not local_path.exists() or not local_path.is_dir():
            raise FileNotFoundError(f"Target repository directory not found: {sanitized}")

        return self._snapshot_local_dir(local_path, sanitized)

    def _snapshot_local_dir(self, local_path: Path, sanitized: str) -> ResolvedRepository:
        tree_digest, file_count, byte_size = compute_tree_digest(local_path)
        commit_sha = self._read_git_head(local_path) or f"local-{tree_digest[:12]}"
        snap_dir = self.snapshots_dir / f"{local_path.name}_{tree_digest[:12]}"

        if not snap_dir.exists():
            tmp_dir = self.snapshots_dir / f".staging_{local_path.name}_{tree_digest[:12]}"
            if tmp_dir.exists():
                shutil.rmtree(tmp_dir, ignore_errors=True)
            shutil.copytree(
                local_path,
                tmp_dir,
                symlinks=False,
                ignore=shutil.ignore_patterns(".git", "__pycache__", ".pytest_cache", ".mypy_cache", "node_modules", ".venv", "venv"),
            )
            self._ensure_git_initialized(tmp_dir)
            tmp_dir.replace(snap_dir)
        else:
            self._ensure_git_initialized(snap_dir)

        license_status = detect_license_status(snap_dir)
        logger.info(
            "Resolved local repository snapshot",
            extra={"extra_fields": {"repo": local_path.name, "tree_digest": tree_digest[:12], "files": file_count}},
        )
        return ResolvedRepository(
            snapshot_path=snap_dir,
            repo_name=local_path.name,
            source_type="local",
            sanitized_locator=str(local_path),
            commit_sha=commit_sha,
            tree_digest=tree_digest,
            file_count=file_count,
            byte_size=byte_size,
            license_status=license_status,
        )

    @staticmethod
    def resolve_remote_head_sha(git_url: str, ref: str = "HEAD") -> Optional[str]:
        """Resolves a remote Git ref SHA via `git ls-remote` without hitting REST API rate limits."""
        env = os.environ.copy()
        env["GIT_TERMINAL_PROMPT"] = "0"
        try:
            res = subprocess.run(
                ["git", "ls-remote", git_url, ref],
                env=env,
                stdin=subprocess.DEVNULL,
                capture_output=True,
                text=True,
                timeout=20,
                check=False,
            )
            if res.returncode == 0 and res.stdout.strip():
                sha = res.stdout.strip().splitlines()[0].split()[0].strip()
                if re.fullmatch(r"[0-9a-fA-F]{40}", sha):
                    return sha
        except Exception:
            pass
        return None

    def _clone_git_repo(self, git_url: str, sanitized_url: str, revision: Optional[str] = None) -> ResolvedRepository:
        repo_name = re.sub(r"\.git$", "", git_url.rstrip("/").split("/")[-1]) or "remote_repo"
        repo_name = re.sub(r"[^A-Za-z0-9_.\-]", "_", repo_name)
        ls_sha = None if revision else self.resolve_remote_head_sha(git_url)
        cache_tag = f"{repo_name}-{ls_sha[:12]}" if ls_sha else repo_name
        clone_dir = self.workspace_dir / f"git_cache_{cache_tag}"

        if clone_dir.exists():
            env = os.environ.copy()
            env["GIT_TERMINAL_PROMPT"] = "0"
            subprocess.run(["git", "checkout", "HEAD", "--", "."], cwd=str(clone_dir), env=env, stdin=subprocess.DEVNULL, capture_output=True)
            subprocess.run(["git", "fetch", "--depth", "1", "origin"], cwd=str(clone_dir), env=env, stdin=subprocess.DEVNULL, capture_output=True, timeout=60)
            subprocess.run(["git", "reset", "--hard", "FETCH_HEAD"], cwd=str(clone_dir), env=env, stdin=subprocess.DEVNULL, capture_output=True)
        else:
            cmd = ["git", "clone", "--depth", "1", git_url, str(clone_dir)]
            env = os.environ.copy()
            env["GIT_TERMINAL_PROMPT"] = "0"
            res = subprocess.run(cmd, env=env, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=90)
            if res.returncode != 0:
                raise RuntimeError(f"Failed to clone repository from {sanitized_url}: {redact_secrets(res.stderr)}")

        if revision:
            subprocess.run(["git", "fetch", "--depth", "1", "origin", revision], cwd=str(clone_dir), stdin=subprocess.DEVNULL, capture_output=True, timeout=60)
            co = subprocess.run(["git", "checkout", revision], cwd=str(clone_dir), stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=30)
            if co.returncode != 0:
                raise RuntimeError(f"Failed to checkout revision '{revision}': {redact_secrets(co.stderr)}")

        commit_sha = self._read_git_head(clone_dir) or "unknown"
        tree_digest, file_count, byte_size = compute_tree_digest(clone_dir)
        snap_dir = self.snapshots_dir / f"{repo_name}_{tree_digest[:12]}"
        if not snap_dir.exists():
            shutil.copytree(
                clone_dir,
                snap_dir,
                symlinks=False,
                ignore=shutil.ignore_patterns(".git", "__pycache__", ".pytest_cache", "node_modules", ".venv", "venv"),
            )
            self._ensure_git_initialized(snap_dir)

        return ResolvedRepository(
            snapshot_path=snap_dir,
            repo_name=repo_name,
            source_type="git",
            sanitized_locator=sanitized_url,
            commit_sha=commit_sha,
            tree_digest=tree_digest,
            file_count=file_count,
            byte_size=byte_size,
            license_status=detect_license_status(snap_dir),
        )

    def _extract_zip(self, zip_path: Path, sanitized: str) -> ResolvedRepository:
        repo_name = re.sub(r"[^A-Za-z0-9_.\-]", "_", zip_path.stem) or "archive_repo"
        staging_dir = self.snapshots_dir / f".zip_staging_{repo_name}"
        if staging_dir.exists():
            shutil.rmtree(staging_dir, ignore_errors=True)
        staging_dir.mkdir(parents=True, exist_ok=True)

        total_uncompressed = 0
        extracted_files = 0

        try:
            with zipfile.ZipFile(zip_path, "r") as zf:
                for info in zf.infolist():
                    # Reject symlinks (Unix mode 0120000)
                    unix_mode = (info.external_attr >> 16) & 0o170000
                    if unix_mode == 0o120000:
                        raise UnsafeRepositoryError(f"Unsafe symlink inside archive: {info.filename}")

                    member_path = Path(info.filename)
                    if member_path.is_absolute() or ".." in member_path.parts:
                        raise UnsafeRepositoryError(f"Zip-slip path traversal detected: {info.filename}")

                    dest = (staging_dir / member_path).resolve()
                    if not str(dest).startswith(str(staging_dir.resolve())):
                        raise UnsafeRepositoryError(f"Zip entry escapes target directory: {info.filename}")

                    if info.is_dir():
                        dest.mkdir(parents=True, exist_ok=True)
                        continue

                    extracted_files += 1
                    if extracted_files > MAX_FILES:
                        raise UnsafeRepositoryError(f"Archive exceeds maximum file count ({MAX_FILES}).")
                    if info.file_size > MAX_SINGLE_FILE_BYTES:
                        raise UnsafeRepositoryError(f"Archive member exceeds max single file size: {info.filename}")
                    total_uncompressed += info.file_size
                    if total_uncompressed > MAX_TOTAL_BYTES:
                        raise UnsafeRepositoryError(f"Archive exceeds max uncompressed size ({MAX_TOTAL_BYTES} bytes).")

                    dest.parent.mkdir(parents=True, exist_ok=True)
                    with zf.open(info, "r") as src, open(dest, "wb") as out:
                        shutil.copyfileobj(src, out, length=65536)

            tree_digest, file_count, byte_size = compute_tree_digest(staging_dir)
            snap_dir = self.snapshots_dir / f"{repo_name}_{tree_digest[:12]}"
            if snap_dir.exists():
                shutil.rmtree(staging_dir, ignore_errors=True)
            else:
                self._ensure_git_initialized(staging_dir)
                staging_dir.replace(snap_dir)

            return ResolvedRepository(
                snapshot_path=snap_dir,
                repo_name=repo_name,
                source_type="zip",
                sanitized_locator=sanitized,
                commit_sha=f"zip-{tree_digest[:12]}",
                tree_digest=tree_digest,
                file_count=file_count,
                byte_size=byte_size,
                license_status=detect_license_status(snap_dir),
            )
        except Exception:
            shutil.rmtree(staging_dir, ignore_errors=True)
            raise

    @staticmethod
    def _read_git_head(path: Path) -> Optional[str]:
        if not (path / ".git").exists():
            return None
        res = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            cwd=str(path),
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=10,
        )
        if res.returncode == 0 and res.stdout.strip():
            return res.stdout.strip()
        return None

    def _ensure_git_initialized(self, path: Path) -> None:
        """Initializes an isolated git repo inside the snapshot to support diffing and rollback."""
        git_dir = path / ".git"
        if not git_dir.exists():
            subprocess.run(["git", "init"], cwd=str(path), stdin=subprocess.DEVNULL, capture_output=True, timeout=15)
            subprocess.run(["git", "config", "user.email", "autoswe@local"], cwd=str(path), stdin=subprocess.DEVNULL, capture_output=True, timeout=10)
            subprocess.run(["git", "config", "user.name", "AutoSWE Snapshot"], cwd=str(path), stdin=subprocess.DEVNULL, capture_output=True, timeout=10)
            subprocess.run(["git", "add", "-A"], cwd=str(path), stdin=subprocess.DEVNULL, capture_output=True, timeout=30)
            subprocess.run(["git", "commit", "-m", "Initial baseline commit"], cwd=str(path), stdin=subprocess.DEVNULL, capture_output=True, timeout=30)
