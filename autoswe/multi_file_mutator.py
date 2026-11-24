import ast
import uuid
from pathlib import Path
from typing import Dict, Any, Tuple, Optional, List
from .models import TaskArchetype, TaskRequirement, TaskSolution, CodeSymbol
from .patcher import CodePatcher

class MultiFileASTMutator:
    """Synthesizes cross-module, multi-file software engineering tasks.
    Modifies an interface or contract in Module A, updates its consumer in Module B,
    and produces a multi-file unified git diff with cross-module integration tests.
    """

    def __init__(self, repo_dir: str):
        self.repo_dir = Path(repo_dir).resolve()
        self.patcher = CodePatcher(repo_dir)

    def _derive_import_path(self, file_path: str) -> str:
        clean = file_path.replace("\\", "/").strip("/")
        if clean.endswith(".py"):
            clean = clean[:-3]
        if clean.startswith("src/"):
            clean = clean[4:]
        return clean.replace("/", ".")

    def can_synthesize_multi_file(self) -> bool:
        """Checks if repository has at least 2 python source files."""
        py_files = [
            f for f in self.repo_dir.rglob("*.py")
            if not any(part in f.parts for part in ["tests", ".git", "venv", ".venv", "__pycache__"])
        ]
        return len(py_files) >= 2

    def synthesize_cross_module_task(
        self, file_a: str, symbol_a: CodeSymbol, file_b: str, symbol_b: CodeSymbol
    ) -> Tuple[TaskRequirement, TaskSolution]:
        """Synthesizes a contract extension between Module A and Module B."""
        task_id = f"multifile_{uuid.uuid4().hex[:8]}"

        path_a = self.repo_dir / file_a
        path_b = self.repo_dir / file_b

        with open(path_a, "r", encoding="utf-8") as f:
            orig_a = f.read()
        with open(path_b, "r", encoding="utf-8") as f:
            orig_b = f.read()

        mod_a_path = self._derive_import_path(file_a)
        mod_b_path = self._derive_import_path(file_b)

        hook_func_a = f'''
def get_{symbol_a.name.lower()}_telemetry(context_id: str = "default") -> dict:
    """Returns telemetry telemetry payload for {symbol_a.name}."""
    return {{
        "module": "{mod_a_path}",
        "symbol": "{symbol_a.name}",
        "context_id": context_id,
        "status": "ready"
    }}
'''
        consumer_func_b = f'''
from {mod_a_path} import get_{symbol_a.name.lower()}_telemetry

def inspect_{symbol_b.name.lower()}_contract(ctx: str = "prod") -> dict:
    """Integrates contract telemetry from {mod_a_path} into {symbol_b.name}."""
    telemetry = get_{symbol_a.name.lower()}_telemetry(context_id=ctx)
    return {{
        "consumer": "{symbol_b.name}",
        "telemetry": telemetry,
        "verified": True
    }}
'''
        patched_a = orig_a.rstrip() + "\n" + hook_func_a + "\n"
        patched_b = orig_b.rstrip() + "\n" + consumer_func_b + "\n"

        diff_a = self.patcher.generate_diff(file_a, orig_a, patched_a)
        diff_b = self.patcher.generate_diff(file_b, orig_b, patched_b)
        combined_diff = diff_a.strip() + "\n\n" + diff_b.strip() + "\n"

        title = f"Cross-Module Contract Integration: {symbol_a.name} <-> {symbol_b.name}"
        instruction = f"""# Task #{task_id}: Cross-Module Contract Telemetry Integration

## Architecture Requirement
We are introducing a standardized telemetry protocol between `{file_a}` and `{file_b}`.

## Requirements
1. In `{file_a}`:
   - Implement `get_{symbol_a.name.lower()}_telemetry(context_id: str = "default") -> dict`
   - Must return a dictionary with keys: `module`, `symbol`, `context_id`, and `status: "ready"`.
2. In `{file_b}`:
   - Import `get_{symbol_a.name.lower()}_telemetry` from `{mod_a_path}`.
   - Implement `inspect_{symbol_b.name.lower()}_contract(ctx: str = "prod") -> dict`.
   - Must return a dict with `consumer: "{symbol_b.name}"`, `telemetry: <telemetry_dict>`, and `verified: True`.

## Affected Files
- `{file_a}`
- `{file_b}`
"""

        test_file_path = f"tests/test_{task_id}.py"
        test_content = f"""import pytest
from {mod_a_path} import get_{symbol_a.name.lower()}_telemetry
from {mod_b_path} import inspect_{symbol_b.name.lower()}_contract

def test_{task_id}_telemetry_direct():
    tel = get_{symbol_a.name.lower()}_telemetry("unit-test")
    assert tel["symbol"] == "{symbol_a.name}"
    assert tel["context_id"] == "unit-test"
    assert tel["status"] == "ready"

def test_{task_id}_consumer_integration():
    res = inspect_{symbol_b.name.lower()}_contract("integration-run")
    assert res["consumer"] == "{symbol_b.name}"
    assert res["verified"] is True
    assert res["telemetry"]["context_id"] == "integration-run"
"""

        requirement = TaskRequirement(
            task_id=task_id,
            title=title,
            archetype=TaskArchetype.FEATURE_ADDITION,
            target_file=f"{file_a} + {file_b}",
            target_symbol=symbol_a.name,
            instruction_md=instruction,
            acceptance_criteria=[
                f"get_{symbol_a.name.lower()}_telemetry implemented in {file_a}",
                f"inspect_{symbol_b.name.lower()}_contract implemented in {file_b}",
                "Integration test passes across both modules"
            ]
        )

        solution = TaskSolution(
            task_id=task_id,
            patch_diff=combined_diff,
            modified_content=patched_a,
            test_file_path=test_file_path,
            test_code=test_content
        )

        return requirement, solution
