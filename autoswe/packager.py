import json
from pathlib import Path
from typing import Dict, Any, List
from .models import TaskRequirement, TaskSolution, ValidationMatrixReport, TaskPackage

class SWEPackager:
    """Exports validated tasks into standard SWE-bench compliant directory bundles."""

    def __init__(self, output_dir: str):
        self.output_dir = Path(output_dir).resolve()
        self.output_dir.mkdir(parents=True, exist_ok=True)

    def export_package(
        self,
        req: TaskRequirement,
        sol: TaskSolution,
        val_report: ValidationMatrixReport,
        repo_name: str,
        base_commit: str = "master"
    ) -> Path:
        task_dir = self.output_dir / req.task_id
        task_dir.mkdir(parents=True, exist_ok=True)

        solution_dir = task_dir / "solution"
        solution_dir.mkdir(exist_ok=True)

        tests_dir = task_dir / "tests"
        tests_dir.mkdir(exist_ok=True)

        # 1. instruction.md
        with open(task_dir / "instruction.md", "w", encoding="utf-8") as f:
            f.write(req.instruction_md)

        # 2. solution/patch.diff
        with open(solution_dir / "patch.diff", "w", encoding="utf-8") as f:
            f.write(sol.patch_diff)

        # 3. tests/test_solution.py
        with open(tests_dir / "test_solution.py", "w", encoding="utf-8") as f:
            f.write(sol.test_code)

        # 4. validation_report.json
        with open(task_dir / "validation_report.json", "w", encoding="utf-8") as f:
            json.dump(val_report.model_dump(), f, indent=2)

        # 5. metadata.json (SWE-bench verified schema)
        metadata = {
            "instance_id": f"{repo_name}__{req.task_id}",
            "repo": repo_name,
            "base_commit": base_commit,
            "archetype": req.archetype.value,
            "title": req.title,
            "target_file": req.target_file,
            "target_symbol": req.target_symbol,
            "acceptance_criteria": req.acceptance_criteria,
            "test_file_path": sol.test_file_path,
            "FAIL_TO_PASS": [f"{sol.test_file_path}::test_{req.task_id}"],
            "PASS_TO_PASS": [f"tests/baseline_test_{repo_name}.py"],
            "verification_status": "VERIFIED" if val_report.is_valid else "FAILED",
            "execution_times": {
                "pre_check_sec": val_report.pre_check.execution_time_sec,
                "post_check_sec": val_report.post_check.execution_time_sec,
                "revert_check_sec": val_report.revert_check.execution_time_sec
            }
        }
        with open(task_dir / "metadata.json", "w", encoding="utf-8") as f:
            json.dump(metadata, f, indent=2)

        return task_dir

    def export_summary(self, packages: List[Dict[str, Any]]) -> Path:
        summary_path = self.output_dir / "benchmark_summary.json"
        with open(summary_path, "w", encoding="utf-8") as f:
            json.dump({
                "total_tasks_generated": len(packages),
                "total_verified": sum(1 for p in packages if p.get("is_verified", False) or p.get("verification_status") == "VERIFIED"),
                "packages": packages
            }, f, indent=2)
        return summary_path

    def export_benchmark_summary(self, packages: List[Dict[str, Any]]) -> Path:
        """Alias for export_summary for SWE-bench verified benchmark exports."""
        return self.export_summary(packages)
