import difflib
import re
import subprocess
from pathlib import Path
from typing import List


class PatchSafetyError(ValueError):
    """Raised when a patch or file operation attempts unsafe path traversal or git corruption."""


def validate_relative_path(rel_path: str) -> Path:
    """Ensures a relative path stays strictly within the repository root and does not touch .git."""
    clean = rel_path.replace("\\", "/").strip()
    if not clean or clean.startswith("/") or re.match(r"^[A-Za-z]:", clean):
        raise PatchSafetyError(f"Absolute paths are forbidden in patches: {rel_path}")
    parts = [p for p in clean.split("/") if p]
    if ".." in parts or ".git" in parts:
        raise PatchSafetyError(f"Unsafe path traversal or .git modification detected: {rel_path}")
    return Path(*parts)


def extract_patch_paths(patch_diff: str) -> List[str]:
    """Extracts all file paths referenced by unified diff headers."""
    paths: List[str] = []
    for line in patch_diff.splitlines():
        if line.startswith("diff --git "):
            tokens = line.split()
            if len(tokens) >= 4:
                for tok in (tokens[2], tokens[3]):
                    if tok.startswith("a/") or tok.startswith("b/"):
                        paths.append(tok[2:])
                    elif tok != "/dev/null":
                        paths.append(tok)
        elif line.startswith("--- ") or line.startswith("+++ "):
            raw = line[4:].strip().split("\t")[0]
            if raw == "/dev/null":
                continue
            if raw.startswith("a/") or raw.startswith("b/"):
                paths.append(raw[2:])
            else:
                paths.append(raw)
    return paths


def validate_patch_paths(patch_diff: str, repo_dir: Path) -> List[str]:
    """Validates every path referenced by a unified diff against the repository root."""
    paths = extract_patch_paths(patch_diff)
    if not paths and patch_diff.strip():
        raise PatchSafetyError("Patch does not contain valid unified diff file headers.")
    root = repo_dir.resolve()
    validated: List[str] = []
    for rel in paths:
        safe_rel = validate_relative_path(rel)
        resolved = (root / safe_rel).resolve()
        if not resolved.is_relative_to(root):
            raise PatchSafetyError(f"Patch path escapes repository root: {rel}")
        if resolved.exists() and resolved.is_symlink():
            raise PatchSafetyError(f"Patch targets symlink, which is forbidden: {rel}")
        validated.append(safe_rel.as_posix())
    return validated


class CodePatcher:
    """Handles unified diff generation, path-validated applying of patches, and clean rollback."""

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
            lineterm="",
        )
        git_header = f"diff --git a/{file_rel_path} b/{file_rel_path}\n"
        return git_header + "\n".join(diff) + "\n"

    def generate_diff(self, file_rel_path: str, original_content: str, modified_content: str) -> str:
        """Alias for create_unified_diff."""
        return self.create_unified_diff(file_rel_path, original_content, modified_content)

    def apply_patch(self, patch_diff: str) -> bool:
        """Validates patch path safety and applies a unified diff patch to the repository."""
        if not patch_diff or not patch_diff.strip():
            return True
        try:
            validate_patch_paths(patch_diff, self.repo_dir)
            res = subprocess.run(
                ["git", "apply", "--whitespace=nowarn"],
                input=patch_diff,
                cwd=str(self.repo_dir),
                capture_output=True,
                text=True,
                timeout=15,
            )
            return res.returncode == 0
        except Exception:
            return False

    def apply_patch_file(self, target_rel_path: str, new_content: str) -> bool:
        """Writes the modified content directly to the target file in repo after path validation."""
        try:
            safe_rel = validate_relative_path(target_rel_path)
        except PatchSafetyError:
            return False
        target_path = (self.repo_dir / safe_rel).resolve()
        if not str(target_path).startswith(str(self.repo_dir)) or not target_path.exists() or target_path.is_symlink():
            return False
        with open(target_path, "w", encoding="utf-8") as f:
            f.write(new_content)
        return True

    def write_test_file(self, test_rel_path: str, test_content: str) -> Path:
        """Writes a new test file into the repository after path validation."""
        safe_rel = validate_relative_path(test_rel_path)
        target_path = (self.repo_dir / safe_rel).resolve()
        if not str(target_path).startswith(str(self.repo_dir)):
            raise PatchSafetyError(f"Test path escapes repo root: {test_rel_path}")
        target_path.parent.mkdir(parents=True, exist_ok=True)
        with open(target_path, "w", encoding="utf-8") as f:
            f.write(test_content)
        return target_path

    def revert_file(self, file_rel_path: str) -> bool:
        """Reverts the specified file using git checkout/restore."""
        try:
            safe_rel = validate_relative_path(file_rel_path)
            res = subprocess.run(
                ["git", "checkout", "HEAD", "--", safe_rel.as_posix()],
                cwd=str(self.repo_dir),
                stdin=subprocess.DEVNULL,
                capture_output=True,
                text=True,
                timeout=15,
            )
            return res.returncode == 0
        except Exception:
            return False

    def remove_file(self, file_rel_path: str) -> bool:
        """Removes a file from the repository (e.g., temporary test file)."""
        try:
            safe_rel = validate_relative_path(file_rel_path)
        except PatchSafetyError:
            return False
        target_path = (self.repo_dir / safe_rel).resolve()
        if target_path.exists() and str(target_path).startswith(str(self.repo_dir)):
            try:
                target_path.unlink()
                return True
            except Exception:
                return False
        return True

    def reset_clean(self) -> bool:
        """Safely resets the target repository directory without touching outside files."""
        try:
            subprocess.run(
                ["git", "checkout", "HEAD", "--", "."],
                cwd=str(self.repo_dir),
                stdin=subprocess.DEVNULL,
                capture_output=True,
                timeout=15,
            )
            tests_dir = self.repo_dir / "tests"
            if tests_dir.exists():
                for pat in ["test_task_*.py", "test_bugfix_*.py", "test_multifile_*.py", "test_eval_*.py"]:
                    for p in tests_dir.glob(pat):
                        try:
                            p.unlink()
                        except Exception:
                            pass
            return True
        except Exception:
            return False
