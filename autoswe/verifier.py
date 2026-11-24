import subprocess
import time
import os
from pathlib import Path
from typing import Dict, Any, Tuple, List, Optional
from .models import ValidationStepResult, ValidationMatrixReport, TaskRequirement, TaskSolution
from .patcher import CodePatcher
from .skills.critic_self_heal import CriticSelfHealer
from .env_detector import EnvironmentDetector

class MatrixVerifier:
    """Implements Clint's 3-Step Validation Matrix in an isolated environment.
    Guarantees mathematically verified tasks:
    1. Pre-Check: Clean repo passes baseline tests (PASS)
    2. Post-Check: Patch applied + test added passes all tests (PASS)
    3. Revert-Check: Patch reverted, test fails (FAIL)
    """

    def __init__(self, repo_dir: str):
        self.repo_dir = Path(repo_dir).resolve()
        self.patcher = CodePatcher(repo_dir)
        self.env_detector = EnvironmentDetector(repo_dir)

    def verify_task(self, req: TaskRequirement, sol: TaskSolution) -> ValidationMatrixReport:
        """Executes the full 3-step matrix."""
        # Ensure clean state before starting
        self.patcher.reset_clean()

        # Step 1: Pre-check (Dynamically discover existing baseline tests in the repo)
        tests_dir = self.repo_dir / "tests"
        baseline_files = []
        if tests_dir.exists():
            for f in tests_dir.glob("test_*.py"):
                if not any(f.name.startswith(pfx) for pfx in ["test_task_", "test_bugfix_", "test_multifile_"]):
                    baseline_files.append(f"tests/{f.name}")

        filter_str = " ".join(baseline_files) if baseline_files else ""
        pre_result = self._run_pytest("Step 1: Baseline Pre-Check", test_filter=filter_str)
        if not pre_result.passed:
            diag = CriticSelfHealer.diagnose_failure(pre_result.stderr, pre_result.stdout)
            self.patcher.reset_clean()
            return ValidationMatrixReport(
                task_id=req.task_id,
                pre_check=pre_result,
                post_check=self._empty_step("Step 2: Post-Implementation Check"),
                revert_check=self._empty_step("Step 3: Revert Negative Check"),
                is_valid=False,
                verdict_summary=f"FAILED: Baseline repo failed pre-check ({diag['error_type']}). {diag['suggested_fix']}"
            )

        # Step 2: Post-check with Autonomous Self-Healing Feedback Loop
        if "+" in req.target_file:
            self.patcher.apply_patch(sol.patch_diff)
        else:
            self.patcher.apply_patch_file(req.target_file, sol.modified_content)
        self.patcher.write_test_file(sol.test_file_path, sol.test_code)

        post_result = self._run_pytest("Step 2: Post-Implementation Check", test_filter=f"{sol.test_file_path}")
        
        # Self-healing attempt if failed
        attempts = 0
        healed_note = ""
        while not post_result.passed and attempts < 2:
            attempts += 1
            diag = CriticSelfHealer.diagnose_failure(post_result.stderr, post_result.stdout)
            
            # Auto-healing action 1: Missing typing imports
            if diag["error_type"] == "NAME_ERROR" and "typing" not in sol.modified_content:
                sol.modified_content = "from typing import Dict, Any, List, Optional, Set, Tuple\n" + sol.modified_content
                self.patcher.apply_patch_file(req.target_file, sol.modified_content)
                post_result = self._run_pytest("Step 2: Post-Implementation Check (Healed Import)", test_filter=f"{sol.test_file_path}")
                if post_result.passed:
                    healed_note = " [Autonomously Healed: Missing Imports]"
                    break
            
            # Auto-healing action 2: Missing __new__ instantiation in test
            if diag["error_type"] == "TYPE_ERROR" and "_make_instance" not in sol.test_code:
                sol.test_code = "def _make_instance(cls):\n    try: return cls()\n    except TypeError: return cls.__new__(cls)\n\n" + sol.test_code
                self.patcher.write_test_file(sol.test_file_path, sol.test_code)
                post_result = self._run_pytest("Step 2: Post-Implementation Check (Healed Instantiation)", test_filter=f"{sol.test_file_path}")
                if post_result.passed:
                    healed_note = " [Autonomously Healed: Constructor Type Guard]"
                    break
            break

        if not post_result.passed:
            diag = CriticSelfHealer.diagnose_failure(post_result.stderr, post_result.stdout)
            self.patcher.reset_clean()
            return ValidationMatrixReport(
                task_id=req.task_id,
                pre_check=pre_result,
                post_check=post_result,
                revert_check=self._empty_step("Step 3: Revert Negative Check"),
                is_valid=False,
                verdict_summary=f"FAILED: Solution failed tests in Step 2 ({diag['error_type']}). {diag['suggested_fix']}"
            )

        # Step 3: Revert Negative Check
        # Revert the code change, KEEP the test file
        if "+" in req.target_file:
            for tf in req.target_file.split("+"):
                self.patcher.revert_file(tf.strip())
        else:
            self.patcher.revert_file(req.target_file)
        revert_run = self._run_pytest("Step 3: Revert Negative Check", test_filter=f"{sol.test_file_path}")

        # In Step 3, the test MUST FAIL to prove the test is not a dummy/tautology!
        revert_passed_expected_failure = (not revert_run.passed) and (revert_run.exit_code != 0)

        # Clean up temporary test file and reset
        self.patcher.reset_clean()

        is_valid = pre_result.passed and post_result.passed and revert_passed_expected_failure
        verdict = (
            "VERIFIED: 100% Valid Task Package! (Pre: PASS, Post: PASS, Revert: EXPECTED FAIL)"
            if is_valid
            else "FAILED: Test did not fail after reverting code patch (Test was ineffective or tautological)."
        )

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
                execution_time_sec=revert_run.execution_time_sec
            ),
            is_valid=is_valid,
            verdict_summary=verdict
        )

    def _run_pytest(self, step_name: str, test_filter: str = "") -> ValidationStepResult:
        start_t = time.time()
        cmd = ["python", "-m", "pytest", "-q"]
        if test_filter:
            cmd.extend(test_filter.split())

        # Configure PYTHONPATH from EnvironmentDetector
        env_meta = self.env_detector.inspect()
        env = os.environ.copy()
        current_pp = env.get("PYTHONPATH", "")
        env["PYTHONPATH"] = f"{env_meta['pythonpath_env']}{os.pathsep}{current_pp}" if current_pp else env_meta['pythonpath_env']

        try:
            res = subprocess.run(
                cmd,
                cwd=str(self.repo_dir),
                env=env,
                stdin=subprocess.DEVNULL,
                capture_output=True,
                text=True,
                timeout=30
            )
            elapsed = time.time() - start_t
            return ValidationStepResult(
                step_name=step_name,
                passed=(res.returncode == 0),
                exit_code=res.returncode,
                stdout=res.stdout,
                stderr=res.stderr,
                execution_time_sec=round(elapsed, 3)
            )
        except Exception as e:
            elapsed = time.time() - start_t
            return ValidationStepResult(
                step_name=step_name,
                passed=False,
                exit_code=999,
                stdout="",
                stderr=str(e),
                execution_time_sec=round(elapsed, 3)
            )

    def _empty_step(self, name: str) -> ValidationStepResult:
        return ValidationStepResult(
            step_name=name,
            passed=False,
            exit_code=-1,
            stdout="",
            stderr="Step skipped due to previous failure",
            execution_time_sec=0.0
        )
