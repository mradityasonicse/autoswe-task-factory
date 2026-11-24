import os
import re
import shutil
import subprocess
from pathlib import Path
from typing import Tuple

class RepositoryResolver:
    """Enterprise Universal Repository Ingestion Engine.
    Accepts:
    1. GitHub / Git HTTPS URL (e.g., https://github.com/psf/requests.git)
    2. Local Directory Path (e.g., C:/projects/my_service)
    3. Zip Archive Path (.zip)
    """

    def __init__(self, workspace_dir: str = "./workspace_repos"):
        self.workspace_dir = Path(workspace_dir).resolve()
        self.workspace_dir.mkdir(parents=True, exist_ok=True)

    def resolve(self, repo_input: str) -> Tuple[Path, str]:
        """Resolves any repo input into a local git-tracked directory path and repo name."""
        repo_input = repo_input.strip()

        # Case 1: Remote Git URL
        if repo_input.startswith("http://") or repo_input.startswith("https://") or repo_input.startswith("git@"):
            return self._clone_git_repo(repo_input)

        # Case 2: Zip archive
        if repo_input.endswith(".zip") and Path(repo_input).is_file():
            return self._extract_zip(Path(repo_input))

        # Case 3: Local Directory
        local_path = Path(repo_input).resolve()
        if not local_path.exists() or not local_path.is_dir():
            raise FileNotFoundError(f"Target repository directory not found: {repo_input}")

        # Ensure local repo has git initialized for patcher diff & rollback
        self._ensure_git_initialized(local_path)
        return local_path, local_path.name

    def _clone_git_repo(self, git_url: str) -> Tuple[Path, str]:
        repo_name = re.sub(r"\.git$", "", git_url.split("/")[-1])
        target_dir = self.workspace_dir / repo_name

        if target_dir.exists():
            # Already cloned, update/clean
            try:
                subprocess.run(["git", "checkout", "HEAD", "--", "."], cwd=str(target_dir), stdin=subprocess.DEVNULL, capture_output=True)
            except Exception:
                pass
            return target_dir, repo_name

        # Clone fresh
        res = subprocess.run(
            ["git", "clone", "--depth", "1", git_url, str(target_dir)],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True
        )
        if res.returncode != 0:
            raise RuntimeError(f"Failed to clone repository from {git_url}: {res.stderr}")

        return target_dir, repo_name

    def _extract_zip(self, zip_path: Path) -> Tuple[Path, str]:
        repo_name = zip_path.stem
        target_dir = self.workspace_dir / repo_name
        if target_dir.exists():
            shutil.rmtree(target_dir, ignore_errors=True)
        shutil.unpack_archive(str(zip_path), str(target_dir))
        self._ensure_git_initialized(target_dir)
        return target_dir, repo_name

    def _ensure_git_initialized(self, path: Path) -> None:
        """If directory is not a git repo, initializes a temporary git repo to support diffing and rollback."""
        git_dir = path / ".git"
        if not git_dir.exists():
            subprocess.run(["git", "init"], cwd=str(path), stdin=subprocess.DEVNULL, capture_output=True)
            subprocess.run(["git", "add", "-A"], cwd=str(path), stdin=subprocess.DEVNULL, capture_output=True)
            subprocess.run(["git", "commit", "-m", "Initial baseline commit"], cwd=str(path), stdin=subprocess.DEVNULL, capture_output=True)
