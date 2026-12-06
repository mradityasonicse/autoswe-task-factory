import os
import sys
from pathlib import Path
from typing import Any, Dict, List


class EnvironmentDetector:
    """Statically detects repository layout, Python manifests, test runners, and PYTHONPATH.
    Never executes untrusted repository code or mutates the source repository during inspection.
    """

    def __init__(self, repo_dir: str):
        self.repo_dir = Path(repo_dir).resolve()

    def inspect(self) -> Dict[str, Any]:
        has_src = (self.repo_dir / "src").is_dir()
        has_tests = (self.repo_dir / "tests").is_dir() or (self.repo_dir / "test").is_dir()

        source_roots = [str(self.repo_dir)]
        if has_src:
            source_roots.append(str(self.repo_dir / "src"))
        if (self.repo_dir / "app").is_dir():
            source_roots.append(str(self.repo_dir / "app"))

        for p in sorted(self.repo_dir.iterdir()):
            if p.is_dir() and not p.name.startswith(".") and (p / "__init__.py").exists():
                if str(p) not in source_roots:
                    source_roots.append(str(p))

        manifests: List[str] = []
        for candidate in (
            "pyproject.toml",
            "requirements.txt",
            "setup.py",
            "setup.cfg",
            "pytest.ini",
            "tox.ini",
            "package.json",
            "tsconfig.json",
            "CMakeLists.txt",
        ):
            if (self.repo_dir / candidate).is_file():
                manifests.append(candidate)

        skip_parts = {"venv", ".venv", "node_modules", "__pycache__", ".git"}
        py_files = [
            p for p in self.repo_dir.rglob("*.py")
            if not any(part.startswith(".") or part in skip_parts for part in p.parts)
        ]
        ts_files = [
            p for p in self.repo_dir.rglob("*.ts")
            if not any(part.startswith(".") or part in skip_parts for part in p.parts)
        ]
        cpp_files = [
            p for p in list(self.repo_dir.rglob("*.cpp")) + list(self.repo_dir.rglob("*.cc"))
            if not any(part.startswith(".") or part in skip_parts for part in p.parts)
        ]

        # Repo-aware baseline test discovery for genuine regression protection
        baseline_test_files: List[str] = []
        for test_root_name in ("tests", "test"):
            test_root = self.repo_dir / test_root_name
            if test_root.is_dir():
                for tf in sorted(test_root.glob("test_*.py")):
                    if not tf.name.startswith(("test_task_", "test_bugfix_", "test_multifile_", "test_eval_", "test_feature_step-")):
                        baseline_test_files.append(f"{test_root_name}/{tf.name}")

        if py_files:
            primary_language = "python"
            test_framework = "pytest"
            build_system = "pip"
            regression_cmd = (
                f"python -m pytest {' '.join(baseline_test_files[:8])} -q"
                if baseline_test_files
                else "python -m pytest -q"
            )
            recommended_cmd = ["python", "-m", "pytest", "-q"]
        elif ts_files:
            primary_language = "typescript"
            test_framework = "vitest"
            build_system = "npm"
            regression_cmd = "npx vitest run --reporter=basic"
            recommended_cmd = ["npx", "vitest", "run"]
        elif cpp_files:
            primary_language = "cpp"
            test_framework = "ctest"
            build_system = "cmake"
            regression_cmd = "ctest --test-dir build --output-on-failure"
            recommended_cmd = ["ctest", "--test-dir", "build", "--output-on-failure"]
        else:
            primary_language = "python"
            test_framework = "pytest"
            build_system = "pip"
            regression_cmd = "python -m pytest -q"
            recommended_cmd = ["python", "-m", "pytest", "-q"]

        python_version_hint = f"{sys.version_info.major}.{sys.version_info.minor}"
        pyproject_path = self.repo_dir / "pyproject.toml"
        if pyproject_path.is_file():
            text = pyproject_path.read_text(encoding="utf-8", errors="ignore")
            if "requires-python" in text:
                for line in text.splitlines():
                    if "requires-python" in line:
                        python_version_hint = line.split("=", 1)[-1].strip().strip('"').strip("'")
                        break

        unsupported_reasons: List[str] = []
        if not py_files and not ts_files and not cpp_files:
            unsupported_reasons.append("No Python, TypeScript, or C++ source files detected in repository.")

        confidence = 0.4
        if py_files or ts_files or cpp_files:
            confidence += 0.25
        if has_tests or baseline_test_files:
            confidence += 0.2
        if manifests:
            confidence += 0.15
        confidence = round(min(confidence, 1.0), 2)

        return {
            "repo_name": self.repo_dir.name,
            "runtime_name": primary_language,
            "runtime_version": python_version_hint if primary_language == "python" else primary_language,
            "primary_language": primary_language,
            "test_framework": test_framework,
            "build_system": build_system,
            "baseline_test_files": baseline_test_files,
            "regression_command": regression_cmd,
            "has_src": has_src,
            "has_tests": has_tests,
            "manifests": manifests,
            "candidate_test_commands": [
                recommended_cmd,
                ["python", "-m", "pytest", "-q"],
            ],
            "recommended_test_command": recommended_cmd,
            "confidence": confidence,
            "supported": len(unsupported_reasons) == 0,
            "unsupported_reasons": unsupported_reasons,
            "source_roots": source_roots,
            "pythonpath_env": os.pathsep.join(source_roots),
        }

    @staticmethod
    def ensure_test_harness(workspace_dir: Path) -> None:
        """Creates tests/conftest.py inside a disposable execution workspace only."""
        tests_dir = workspace_dir / "tests"
        tests_dir.mkdir(parents=True, exist_ok=True)
        conftest_path = tests_dir / "conftest.py"
        if not conftest_path.exists():
            conftest_content = """import sys
from pathlib import Path
repo_root = Path(__file__).parent.parent
sys.path.insert(0, str(repo_root))
for sub in ["src", "app", "lib"]:
    cand = repo_root / sub
    if cand.is_dir():
        sys.path.insert(0, str(cand))
"""
            conftest_path.write_text(conftest_content, encoding="utf-8")
