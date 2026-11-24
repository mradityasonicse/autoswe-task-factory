import difflib
import subprocess
from pathlib import Path
from typing import Tuple

class CodePatcher:
    """Handles unified diff generation, safe applying of patches, and clean rollback."""

    def __init__(self, repo_dir: str):
        self.repo_dir = Path(repo_dir).resolve()

    def create_unified_diff(self, file_rel_path: str, original_content: str, modified_content: str) -> str:
        orig_lines = original_content.splitlines()
        mod_lines = modified_content.splitlines()
        
        diff = difflib.unified_diff(
            orig_lines,
            mod_lines,
            fromfile=f"a/{file_rel_path}",
            tofile=f"b/{file_rel_path}",
            lineterm=""
        )
        git_header = f"diff --git a/{file_rel_path} b/{file_rel_path}\n"
        return git_header + "\n".join(diff) + "\n"

    def generate_diff(self, file_rel_path: str, original_content: str, modified_content: str) -> str:
        """Alias for create_unified_diff."""
        return self.create_unified_diff(file_rel_path, original_content, modified_content)

    def apply_patch(self, patch_diff: str) -> bool:
        """Applies a unified diff patch to the repository."""
        if not patch_diff or not patch_diff.strip():
            return True
        try:
            res = subprocess.run(
                ["git", "apply", "--whitespace=nowarn"],
                input=patch_diff,
                cwd=str(self.repo_dir),
                capture_output=True,
                text=True
            )
            return res.returncode == 0
        except Exception:
            return False

    def apply_patch_file(self, target_rel_path: str, new_content: str) -> bool:
        """Writes the modified content directly to the target file in repo."""
        target_path = self.repo_dir / target_rel_path
        if not target_path.exists():
            return False
        with open(target_path, "w", encoding="utf-8") as f:
            f.write(new_content)
        return True

    def write_test_file(self, test_rel_path: str, test_content: str) -> Path:
        """Writes a new test file into the repository."""
        target_path = self.repo_dir / test_rel_path
        target_path.parent.mkdir(parents=True, exist_ok=True)
        with open(target_path, "w", encoding="utf-8") as f:
            f.write(test_content)
        return target_path

    def revert_file(self, file_rel_path: str) -> bool:
        """Reverts the specified file using git checkout/restore."""
        try:
            res = subprocess.run(
                ["git", "checkout", "HEAD", "--", file_rel_path],
                cwd=str(self.repo_dir),
                stdin=subprocess.DEVNULL,
                capture_output=True,
                text=True
            )
            return res.returncode == 0
        except Exception:
            return False

    def remove_file(self, file_rel_path: str) -> bool:
        """Removes a file from the repository (e.g., temporary test file)."""
        target_path = self.repo_dir / file_rel_path
        if target_path.exists():
            try:
                target_path.unlink()
                return True
            except Exception:
                return False
        return True

    def reset_clean(self) -> bool:
        """Safely resets the target repository directory without touching outside files."""
        try:
            # Revert tracked modifications inside repo_dir only
            subprocess.run(
                ["git", "checkout", "HEAD", "--", "."],
                cwd=str(self.repo_dir),
                stdin=subprocess.DEVNULL,
                capture_output=True
            )
            # Clean up generated task test files
            tests_dir = self.repo_dir / "tests"
            if tests_dir.exists():
                for pat in ["test_task_*.py", "test_bugfix_*.py", "test_multifile_*.py"]:
                    for p in tests_dir.glob(pat):
                        try:
                            p.unlink()
                        except Exception:
                            pass
            return True
        except Exception:
            return False
