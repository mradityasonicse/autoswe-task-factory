from pathlib import Path
from typing import List

from .models import (
    FailureCategory,
    TaskRequirement,
    TaskSolution,
    ValidationMatrixReport,
    ValidationStepResult,
)
from .observability import get_logger, metrics
from .patcher import CodePatcher
from .sandbox import ExecutionSandbox, SandboxResult

logger = get_logger("verifier")


def classify_pytest_outcome(exit_code: int, stdout: str, stderr: str, stage: str) -> FailureCategory:
    """Classifies pytest execution failures into machine-readable taxonomy categories.
    Distinguishes real assertion/feature failures from setup/collection crashes or timeouts.
    """
    if exit_code == 0:
        if stage == "revert":
            return FailureCategory.REVERT_EXPECTED_FAILURE_MISSING
        return FailureCategory.NONE

    combined = f"{stdout}\n{stderr}"
    if exit_code == 124 or "timed out" in combined.lower():
        return FailureCategory.TIMEOUT
    if "MemoryError" in combined or "Cannot allocate memory" in combined:
        return FailureCategory.RESOURCE_LIMIT

    is_syntax_or_setup = any(
        marker in combined
        for marker in ("SyntaxError", "IndentationError", "TabError", "ModuleNotFoundError", "INTERNALERROR")
    )

    if stage == "pre":
        return FailureCategory.TEST_COLLECTION_ERROR if (exit_code == 2 or is_syntax_or_setup) else FailureCategory.BASELINE_REGRESSION

    if stage == "post":
        return FailureCategory.TEST_COLLECTION_ERROR if (exit_code == 2 or is_syntax_or_setup) else FailureCategory.PATCHED_ASSERTION_FAILURE

    # Stage == "revert"
    # Additive standalone function tests may raise `ImportError: cannot import name '<new_fn>'` at collection.
    # That is a valid missing-feature failure, whereas SyntaxError / ModuleNotFoundError / other collection crashes are NOT.
    if is_syntax_or_setup:
        return FailureCategory.REVERT_SETUP_FAILURE
    if exit_code == 2 and "cannot import name" not in combined:
        return FailureCategory.REVERT_SETUP_FAILURE
    return FailureCategory.NONE


class MatrixVerifier:
    """Implements Clint's 3-Step Validation Matrix in completely isolated per-stage workspaces:
    1. Pre-Check (Clean B): Baseline tests PASS
    2. Post-Check (B + P + T): Patch applied + baseline & target tests PASS
    3. Revert-Check (B + T, no P): Target tests FAIL for an intended feature assertion/missing symbol (NOT syntax/setup error)
    """

    def __init__(self, repo_dir: str, timeout_sec: int = 30, prefer_docker: bool = False):
        self.repo_dir = Path(repo_dir).resolve()
        self.timeout_sec = timeout_sec
        self.sandbox = ExecutionSandbox(str(self.repo_dir), prefer_docker=prefer_docker)

    def _discover_baseline_files(self, ws_repo: Path) -> List[str]:
        tests_dir = ws_repo / "tests"
        baseline_files: List[str] = []
        if tests_dir.exists():
            for f in sorted(tests_dir.glob("test_*.py")):
                if not any(f.name.startswith(pfx) for pfx in ["test_task_", "test_bugfix_", "test_multifile_", "test_eval_"]):
                    baseline_files.append(f"tests/{f.name}")
        return baseline_files

    def _run_stage(self, ws_repo: Path, step_name: str, test_args: List[str], stage: str) -> ValidationStepResult:
        res: SandboxResult = self.sandbox.execute_test(
            timeout_sec=self.timeout_sec,
            workspace_dir=ws_repo,
            extra_args=test_args,
        )
        failure_cat = classify_pytest_outcome(res.exit_code, res.stdout, res.stderr, stage=stage)
        return ValidationStepResult(
            step_name=step_name,
            passed=res.passed,
            exit_code=res.exit_code,
            stdout=res.stdout,
            stderr=res.stderr,
            execution_time_sec=res.duration_sec,
            failure_category=failure_cat,
        )

    def _apply_solution_to_workspace(self, ws_repo: Path, req: TaskRequirement, sol: TaskSolution) -> bool:
        patcher = CodePatcher(str(ws_repo))
        if "+" in req.target_file:
            applied = patcher.apply_patch(sol.patch_diff)
        else:
            applied = patcher.apply_patch_file(req.target_file, sol.modified_content)
        if not applied:
            return False
        patcher.write_test_file(sol.test_file_path, sol.test_code)
        return True

    def verify_task(self, req: TaskRequirement, sol: TaskSolution) -> ValidationMatrixReport:
        """Executes the full 3-step matrix across 3 separate disposable workspaces."""
        metrics.inc("verifier.runs_total")

        # ------------------------------------------------------------------
        # Step 1: Pre-Check in clean disposable workspace B
        # ------------------------------------------------------------------
        with self.sandbox.create_disposable_workspace() as tmp_pre:
            ws_pre = Path(tmp_pre) / "repo"
            baseline_files = self._discover_baseline_files(ws_pre)
            if baseline_files:
                pre_result = self._run_stage(ws_pre, "Step 1: Baseline Pre-Check", baseline_files, stage="pre")
            else:
                pre_result = ValidationStepResult(
                    step_name="Step 1: Baseline Pre-Check",
                    passed=True,
                    exit_code=0,
                    stdout="No existing baseline tests found; baseline considered clean.",
                    stderr="",
                    execution_time_sec=0.0,
                    failure_category=FailureCategory.NONE,
                )

        if not pre_result.passed:
            metrics.inc("verifier.failed_pre_check")
            cat = pre_result.failure_category or FailureCategory.BASELINE_REGRESSION
            return ValidationMatrixReport(
                task_id=req.task_id,
                pre_check=pre_result,
                post_check=self._empty_step("Step 2: Post-Implementation Check"),
                revert_check=self._empty_step("Step 3: Revert Negative Check"),
                is_valid=False,
                failure_category=cat,
                verdict_summary=f"FAILED ({cat.value}): Baseline repository failed pre-check.",
            )

        # ------------------------------------------------------------------
        # Step 2: Post-Check in fresh disposable workspace (B + P + T)
        # ------------------------------------------------------------------
        healed_note = ""
        with self.sandbox.create_disposable_workspace() as tmp_post:
            ws_post = Path(tmp_post) / "repo"
            if not self._apply_solution_to_workspace(ws_post, req, sol):
                metrics.inc("verifier.failed_patch_apply")
                err_step = ValidationStepResult(
                    step_name="Step 2: Post-Implementation Check",
                    passed=False,
                    exit_code=1,
                    stdout="",
                    stderr="Patch path safety or git apply failed.",
                    execution_time_sec=0.0,
                    failure_category=FailureCategory.PATCH_APPLY_ERROR,
                )
                return ValidationMatrixReport(
                    task_id=req.task_id,
                    pre_check=pre_result,
                    post_check=err_step,
                    revert_check=self._empty_step("Step 3: Revert Negative Check"),
                    is_valid=False,
                    failure_category=FailureCategory.PATCH_APPLY_ERROR,
                    verdict_summary="FAILED (PATCH_APPLY_ERROR): Patch failed safety validation or could not be applied.",
                )

            baseline_files = self._discover_baseline_files(ws_post)
            post_targets = baseline_files + [sol.test_file_path]
            post_result = self._run_stage(ws_post, "Step 2: Post-Implementation Check", post_targets, stage="post")

            # Bounded self-healing loop (imports / constructor guard)
            if not post_result.passed:
                combined = f"{post_result.stderr}\n{post_result.stdout}"
                patcher = CodePatcher(str(ws_post))
                if "NameError" in combined and "typing" not in sol.modified_content and "+" not in req.target_file:
                    orig_file = (self.repo_dir / req.target_file).read_text(encoding="utf-8")
                    sol.modified_content = "from typing import Dict, Any, List, Optional, Set, Tuple\n" + sol.modified_content
                    sol.patch_diff = patcher.create_unified_diff(req.target_file, orig_file, sol.modified_content)
                    patcher.apply_patch_file(req.target_file, sol.modified_content)
                    post_result = self._run_stage(ws_post, "Step 2: Post-Implementation Check (Healed Import)", post_targets, stage="post")
                    if post_result.passed:
                        healed_note = " [Autonomously Healed: Missing Imports]"
                elif "TypeError" in combined and "_make_instance" not in sol.test_code:
                    sol.test_code = (
                        "def _make_instance(cls):\n    try: return cls()\n    except TypeError: return cls.__new__(cls)\n\n"
                        + sol.test_code
                    )
                    patcher.write_test_file(sol.test_file_path, sol.test_code)
                    post_result = self._run_stage(ws_post, "Step 2: Post-Implementation Check (Healed Instantiation)", post_targets, stage="post")
                    if post_result.passed:
                        healed_note = " [Autonomously Healed: Constructor Type Guard]"

        if not post_result.passed:
            metrics.inc("verifier.failed_post_check")
            cat = post_result.failure_category or FailureCategory.PATCHED_ASSERTION_FAILURE
            return ValidationMatrixReport(
                task_id=req.task_id,
                pre_check=pre_result,
                post_check=post_result,
                revert_check=self._empty_step("Step 3: Revert Negative Check"),
                is_valid=False,
                failure_category=cat,
                verdict_summary=f"FAILED ({cat.value}): Solution failed baseline or target tests in Step 2.",
            )

        # ------------------------------------------------------------------
        # Step 3: Revert-Check in fresh disposable workspace (B + T, no P)
        # ------------------------------------------------------------------
        with self.sandbox.create_disposable_workspace() as tmp_revert:
            ws_revert = Path(tmp_revert) / "repo"
            CodePatcher(str(ws_revert)).write_test_file(sol.test_file_path, sol.test_code)
            revert_run = self._run_stage(ws_revert, "Step 3: Revert Negative Check", [sol.test_file_path], stage="revert")

        revert_cat = revert_run.failure_category or FailureCategory.NONE
        # Step 3 succeeds ONLY when tests fail (exit_code != 0) AND failure is NOT a syntax/setup/timeout crash
        revert_passed_expected_failure = (not revert_run.passed) and (revert_run.exit_code != 0) and (revert_cat == FailureCategory.NONE)

        is_valid = pre_result.passed and post_result.passed and revert_passed_expected_failure
        final_cat = FailureCategory.NONE if is_valid else (revert_cat if revert_cat != FailureCategory.NONE else FailureCategory.REVERT_EXPECTED_FAILURE_MISSING)

        if is_valid:
            metrics.inc("verifier.verified_tasks")
            verdict = f"VERIFIED: 100% Valid Task Package! (Pre: PASS, Post: PASS, Revert: EXPECTED FAIL){healed_note}"
        else:
            metrics.inc("verifier.failed_revert_check")
            verdict = f"FAILED ({final_cat.value}): Revert check did not prove test validity."

        return ValidationMatrixReport(
            task_id=req.task_id,
            pre_check=pre_result,
            post_check=post_result,
            revert_check=ValidationStepResult(
                step_name="Step 3: Revert Negative Check",
                passed=revert_passed_expected_failure,
                exit_code=revert_run.exit_code,
                stdout=revert_run.stdout,
                stderr=revert_run.stderr,
                execution_time_sec=revert_run.execution_time_sec,
                failure_category=revert_cat,
            ),
            is_valid=is_valid,
            failure_category=final_cat,
            verdict_summary=verdict,
        )

    def _empty_step(self, name: str) -> ValidationStepResult:
        return ValidationStepResult(
            step_name=name,
            passed=False,
            exit_code=-1,
            stdout="",
            stderr="Step skipped due to previous failure",
            execution_time_sec=0.0,
            failure_category=FailureCategory.NONE,
        )
