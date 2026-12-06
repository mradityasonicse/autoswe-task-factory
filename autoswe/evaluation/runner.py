import tempfile
import shutil
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List

from ..env_detector import EnvironmentDetector
from ..models import FailureCategory
from ..observability import get_logger, metrics
from ..patcher import CodePatcher, PatchSafetyError, validate_patch_paths
from ..sandbox import ExecutionSandbox
from ..verifier import classify_pytest_outcome

logger = get_logger("evaluation.runner")


@dataclass
class EvaluationOutcome:
    passed: bool
    result: str  # "passed" | "failed" | "error"
    failure_category: FailureCategory
    score: float
    duration_sec: float
    exit_code: int
    stdout: str
    stderr: str
    sandboxed_by: str
    scoring_policy: str


class EvaluationRunner:
    """Isolated benchmark evaluation runner.
    Receives ONLY the pinned base snapshot, task tests, and candidate patch submission.
    The reference patch (`solution/patch.diff`) is strictly never mounted or exposed here.
    """

    def __init__(self, prefer_docker: bool = False, timeout_sec: int = 30):
        self.prefer_docker = prefer_docker
        self.timeout_sec = timeout_sec

    def evaluate_submission(
        self,
        snapshot_dir: str | Path,
        test_file_path: str,
        test_code: str,
        candidate_patch_diff: str,
        scoring_policy: str = "tests_v1",
    ) -> EvaluationOutcome:
        metrics.inc("evaluation.runs_total")
        base_path = Path(snapshot_dir).resolve()
        if not base_path.exists():
            return EvaluationOutcome(
                passed=False,
                result="error",
                failure_category=FailureCategory.SANDBOX_ERROR,
                score=0.0,
                duration_sec=0.0,
                exit_code=-1,
                stdout="",
                stderr=f"Pinned repository snapshot not found: {base_path}",
                sandboxed_by="subprocess_jail",
                scoring_policy=scoring_policy,
            )

        with tempfile.TemporaryDirectory(prefix="autoswe_eval_") as tmp:
            ws = Path(tmp) / "repo"
            shutil.copytree(
                base_path,
                ws,
                symlinks=False,
                ignore=shutil.ignore_patterns("__pycache__", ".pytest_cache", ".venv", "venv"),
            )
            EnvironmentDetector.ensure_test_harness(ws)
            patcher = CodePatcher(str(ws))

            try:
                validate_patch_paths(candidate_patch_diff, ws)
            except PatchSafetyError as exc:
                metrics.inc("evaluation.rejected_unsafe_patch")
                return EvaluationOutcome(
                    passed=False,
                    result="error",
                    failure_category=FailureCategory.PATCH_APPLY_ERROR,
                    score=0.0,
                    duration_sec=0.0,
                    exit_code=1,
                    stdout="",
                    stderr=f"Candidate patch rejected by path safety guard: {exc}",
                    sandboxed_by="subprocess_jail",
                    scoring_policy=scoring_policy,
                )

            if not patcher.apply_patch(candidate_patch_diff):
                metrics.inc("evaluation.patch_apply_failed")
                return EvaluationOutcome(
                    passed=False,
                    result="failed",
                    failure_category=FailureCategory.PATCH_APPLY_ERROR,
                    score=0.0,
                    duration_sec=0.0,
                    exit_code=1,
                    stdout="",
                    stderr="Candidate patch failed to apply cleanly on pinned base revision.",
                    sandboxed_by="subprocess_jail",
                    scoring_policy=scoring_policy,
                )

            patcher.write_test_file(test_file_path, test_code)

            # Discover baseline regression tests + target test
            tests_dir = ws / "tests"
            test_targets: List[str] = []
            if tests_dir.exists():
                for f in sorted(tests_dir.glob("test_*.py")):
                    rel = f"tests/{f.name}"
                    if rel != test_file_path and not any(f.name.startswith(p) for p in ("test_task_", "test_bugfix_", "test_multifile_", "test_eval_")):
                        test_targets.append(rel)
            test_targets.append(test_file_path)

            sandbox = ExecutionSandbox(str(ws), prefer_docker=self.prefer_docker)
            res = sandbox.execute_test(timeout_sec=self.timeout_sec, workspace_dir=ws, extra_args=test_targets)
            cat = classify_pytest_outcome(res.exit_code, res.stdout, res.stderr, stage="post")

            if res.passed:
                metrics.inc("evaluation.passed_total")
            else:
                metrics.inc("evaluation.failed_total")
            metrics.observe("evaluation.duration", res.duration_sec)

            return EvaluationOutcome(
                passed=res.passed,
                result="passed" if res.passed else ("error" if cat in {FailureCategory.TEST_COLLECTION_ERROR, FailureCategory.TIMEOUT, FailureCategory.SANDBOX_ERROR} else "failed"),
                failure_category=cat,
                score=1.0 if res.passed else 0.0,
                duration_sec=res.duration_sec,
                exit_code=res.exit_code,
                stdout=res.stdout,
                stderr=res.stderr,
                sandboxed_by=res.sandboxed_by,
                scoring_policy=scoring_policy,
            )
