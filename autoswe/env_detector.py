import os
import sys
from pathlib import Path
from typing import Dict, Any, List, Optional

class EnvironmentDetector:
    """Detects repository structure, source roots, test configurations, and sets up PYTHONPATH."""

    def __init__(self, repo_dir: str):
        self.repo_dir = Path(repo_dir).resolve()

    def inspect(self) -> Dict[str, Any]:
        has_src = (self.repo_dir / "src").is_dir()
        has_tests = (self.repo_dir / "tests").is_dir() or (self.repo_dir / "test").is_dir()
        
        # Discover package directories
        source_roots = [str(self.repo_dir)]
        if has_src:
            source_roots.append(str(self.repo_dir / "src"))
        if (self.repo_dir / "app").is_dir():
            source_roots.append(str(self.repo_dir / "app"))

        # Find all python package subfolders with __init__.py
        for p in self.repo_dir.iterdir():
            if p.is_dir() and not p.name.startswith(".") and (p / "__init__.py").exists():
                source_roots.append(str(p))

        # Ensure tests directory exists for task verification
        tests_dir = self.repo_dir / "tests"
        if not tests_dir.exists():
            tests_dir.mkdir(parents=True, exist_ok=True)
            # Add conftest to wire source_roots into sys.path
            conftest_path = tests_dir / "conftest.py"
            if not conftest_path.exists():
                conftest_content = f"""import sys
from pathlib import Path
repo_root = Path(__file__).parent.parent
sys.path.insert(0, str(repo_root))
for sub in ["src", "app", "lib"]:
    cand = repo_root / sub
    if cand.is_dir():
        sys.path.insert(0, str(cand))
"""
                with open(conftest_path, "w", encoding="utf-8") as f:
                    f.write(conftest_content)

        return {
            "repo_name": self.repo_dir.name,
            "has_src": has_src,
            "has_tests": has_tests,
            "source_roots": source_roots,
            "pythonpath_env": os.pathsep.join(source_roots)
        }
