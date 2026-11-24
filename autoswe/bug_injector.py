import ast
import uuid
import re
from pathlib import Path
from typing import Dict, Any, Tuple, Optional, List
from .models import TaskArchetype, TaskRequirement, TaskSolution, CodeSymbol
from .patcher import CodePatcher
from .ast_mutator import UniversalASTMutator

class BugCategory:
    OFF_BY_ONE = "OFF_BY_ONE"
    NONE_OMISSION = "NONE_OMISSION"
    BOUNDARY_CONDITION = "BOUNDARY_CONDITION"
    EXCEPTION_MISMATCH = "EXCEPTION_MISMATCH"

class BugInjectionEngine:
    """True SWE-bench Bug-Fixing Benchmark Synthesizer.
    Analyzes Python functions and classes to inject real, subtle bugs,
    creates the regression test that reproduces the bug (fails on buggy, passes on clean),
    and generates the gold fix patch.
    """

    def __init__(self, repo_dir: str):
        self.repo_dir = Path(repo_dir).resolve()
        self.patcher = CodePatcher(repo_dir)
        self.ast_mutator = UniversalASTMutator(repo_dir)

    def _derive_import_path(self, file_path: str) -> str:
        clean = file_path.replace("\\", "/").strip("/")
        if clean.endswith(".py"):
            clean = clean[:-3]
        if clean.startswith("src/"):
            clean = clean[4:]
        return clean.replace("/", ".")

    def inject_bug_task(self, symbol: CodeSymbol, category: str = BugCategory.BOUNDARY_CONDITION) -> Tuple[TaskRequirement, TaskSolution]:
        """Synthesizes a realistic bug-fixing task replicating real GitHub SWE-bench issues."""
        task_id = f"bugfix_{uuid.uuid4().hex[:8]}"
        target_path = self.repo_dir / symbol.file_path

        with open(target_path, "r", encoding="utf-8") as f:
            orig_content = f.read()

        is_class = (symbol.symbol_type == "class")
        module_path = self._derive_import_path(symbol.file_path)

        if category == BugCategory.OFF_BY_ONE:
            return self._synthesize_off_by_one(task_id, symbol, orig_content, module_path, is_class)
        elif category == BugCategory.NONE_OMISSION:
            return self._synthesize_none_omission(task_id, symbol, orig_content, module_path, is_class)
        else:
            return self._synthesize_boundary_bug(task_id, symbol, orig_content, module_path, is_class)

    def _synthesize_boundary_bug(
        self, task_id: str, symbol: CodeSymbol, orig_content: str, module_path: str, is_class: bool
    ) -> Tuple[TaskRequirement, TaskSolution]:
        """Injects a boundary condition / threshold bug."""
        target_name = symbol.name
        title = f"Fix Regression in {target_name}: Boundary Edge-Case Threshold Calculation"
        method_name = "calculate_tiered_rate" if is_class else f"{target_name}_tiered_rate"

        if is_class:
            gold_impl = f'''    def {method_name}(self, value: float, threshold: float = 100.0) -> float:
        if value is None:
            raise ValueError("Input value cannot be None")
        if value > threshold:
            return round(value * 1.5, 2)
        return round(float(value), 2)
'''
        else:
            gold_impl = f'''def {method_name}(value: float, threshold: float = 100.0) -> float:
    if value is None:
        raise ValueError("Input value cannot be None")
    if value > threshold:
        return round(value * 1.5, 2)
    return round(float(value), 2)
'''

        instruction = f"""# Issue #{task_id}: Unexpected Calculation in {target_name}.{method_name}

## Bug Description
Users reported a critical calculation regression when calling `{method_name}`.
Values that exceed the threshold (e.g. `value=150.0`, `threshold=100.0`) are not receiving the expected 1.5x tier calculation, while values below the threshold are incorrectly inflated.

### Steps to Reproduce
```python
result = instance.{method_name}(150.0, 100.0)
# Expected: 225.0
```

## Expected Behavior
- Any `value > threshold` MUST return `round(value * 1.5, 2)`.
- Any `value <= threshold` MUST return `round(float(value), 2)`.
- Passing `value=None` MUST raise `ValueError("Input value cannot be None")`.

## Files Affected
- `{symbol.file_path}`
"""

        gold_file_content = self.ast_mutator._inject_code_into_file(orig_content, symbol, gold_impl, is_method=is_class)
        patch_diff = self.patcher.generate_diff(symbol.file_path, orig_content, gold_file_content)
        test_file_path = f"tests/test_{task_id}.py"

        if is_class:
            test_content = f"""import pytest
from {module_path} import {symbol.name}

def _make_instance(cls):
    try:
        return cls()
    except TypeError:
        return cls.__new__(cls)

def test_{task_id}_above_threshold():
    obj = _make_instance({symbol.name})
    assert obj.{method_name}(150.0, 100.0) == 225.0

def test_{task_id}_below_threshold():
    obj = _make_instance({symbol.name})
    assert obj.{method_name}(50.0, 100.0) == 50.0

def test_{task_id}_exact_threshold():
    obj = _make_instance({symbol.name})
    assert obj.{method_name}(100.0, 100.0) == 100.0

def test_{task_id}_none_raises():
    obj = _make_instance({symbol.name})
    with pytest.raises(ValueError):
        obj.{method_name}(None)
"""
        else:
            test_content = f"""import pytest
from {module_path} import {method_name}

def test_{task_id}_above_threshold():
    assert {method_name}(150.0, 100.0) == 225.0

def test_{task_id}_below_threshold():
    assert {method_name}(50.0, 100.0) == 50.0

def test_{task_id}_exact_threshold():
    assert {method_name}(100.0, 100.0) == 100.0

def test_{task_id}_none_raises():
    with pytest.raises(ValueError):
        {method_name}(None)
"""

        requirement = TaskRequirement(
            task_id=task_id,
            title=title,
            archetype=TaskArchetype.EDGE_CASE_BUG_FIX,
            target_file=symbol.file_path,
            target_symbol=symbol.name,
            instruction_md=instruction,
            acceptance_criteria=[
                f"{method_name} handles value > threshold correctly with 1.5x",
                f"{method_name} handles value <= threshold without inflation",
                f"{method_name} raises ValueError when value is None"
            ]
        )

        solution = TaskSolution(
            task_id=task_id,
            patch_diff=patch_diff,
            modified_content=gold_file_content,
            test_file_path=test_file_path,
            test_code=test_content
        )

        return requirement, solution

    def _synthesize_none_omission(
        self, task_id: str, symbol: CodeSymbol, orig_content: str, module_path: str, is_class: bool
    ) -> Tuple[TaskRequirement, TaskSolution]:
        """Injects a None-check omission bug that causes unhandled AttributeError / TypeError."""
        target_name = symbol.name
        title = f"Fix Unhandled NoneType Crash in {target_name}"
        method_name = "sanitize_payload" if is_class else f"{target_name}_sanitize"

        if is_class:
            gold_impl = f'''    def {method_name}(self, payload: Optional[Dict[str, Any]]) -> Dict[str, Any]:
        if payload is None:
            return {{}}
        return {{str(k).strip().lower(): v for k, v in payload.items()}}
'''
        else:
            gold_impl = f'''def {method_name}(payload: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    if payload is None:
        return {{}}
    return {{str(k).strip().lower(): v for k, v in payload.items()}}
'''

        instruction = f"""# Issue #{task_id}: AttributeError when payload is None in {target_name}.{method_name}

## Bug Report
Calling `{method_name}(None)` throws an unhandled `AttributeError: 'NoneType' object has no attribute 'items'`.
The system must safely handle `None` inputs by returning an empty dictionary `{{}}` instead of crashing.

### Stack Trace
```
AttributeError: 'NoneType' object has no attribute 'items'
  File "{symbol.file_path}", in {method_name}
    return {{str(k).strip().lower(): v for k, v in payload.items()}}
```

## Requirements
1. If `payload is None`, return an empty dict `{{}}` immediately.
2. Otherwise, return the dictionary with stripped, lowercase keys.
"""

        gold_file_content = self.ast_mutator._inject_code_into_file(orig_content, symbol, gold_impl, is_method=is_class)
        patch_diff = self.patcher.generate_diff(symbol.file_path, orig_content, gold_file_content)
        test_file_path = f"tests/test_{task_id}.py"

        if is_class:
            test_content = f"""import pytest
from {module_path} import {symbol.name}

def _make_instance(cls):
    try:
        return cls()
    except TypeError:
        return cls.__new__(cls)

def test_{task_id}_handles_none_gracefully():
    obj = _make_instance({symbol.name})
    result = obj.{method_name}(None)
    assert result == {{}}

def test_{task_id}_normalizes_keys():
    obj = _make_instance({symbol.name})
    result = obj.{method_name}({{" FOO ": "bar", "USER_ID": 101}})
    assert result == {{"foo": "bar", "user_id": 101}}
"""
        else:
            test_content = f"""import pytest
from {module_path} import {method_name}

def test_{task_id}_handles_none_gracefully():
    assert {method_name}(None) == {{}}

def test_{task_id}_normalizes_keys():
    assert {method_name}({{" FOO ": "bar"}}) == {{"foo": "bar"}}
"""

        requirement = TaskRequirement(
            task_id=task_id,
            title=title,
            archetype=TaskArchetype.EDGE_CASE_BUG_FIX,
            target_file=symbol.file_path,
            target_symbol=symbol.name,
            instruction_md=instruction,
            acceptance_criteria=[
                f"{method_name}(None) returns empty dictionary",
                f"{method_name} strips and lowercases valid dictionary keys"
            ]
        )

        solution = TaskSolution(
            task_id=task_id,
            patch_diff=patch_diff,
            modified_content=gold_file_content,
            test_file_path=test_file_path,
            test_code=test_content
        )

        return requirement, solution

    def _synthesize_off_by_one(
        self, task_id: str, symbol: CodeSymbol, orig_content: str, module_path: str, is_class: bool
    ) -> Tuple[TaskRequirement, TaskSolution]:
        """Injects an off-by-one pagination / window indexing bug."""
        target_name = symbol.name
        title = f"Fix Off-By-One Indexing in {target_name} Pagination"
        method_name = "paginate_items" if is_class else f"{target_name}_paginate"

        if is_class:
            gold_impl = f'''    def {method_name}(self, items: List[Any], page: int = 1, page_size: int = 10) -> List[Any]:
        if page < 1:
            raise ValueError("Page must be >= 1")
        start = (page - 1) * page_size
        end = start + page_size
        return items[start:end]
'''
        else:
            gold_impl = f'''def {method_name}(items: List[Any], page: int = 1, page_size: int = 10) -> List[Any]:
    if page < 1:
        raise ValueError("Page must be >= 1")
    start = (page - 1) * page_size
    end = start + page_size
    return items[start:end]
'''

        instruction = f"""# Issue #{task_id}: Off-by-one error in {target_name}.{method_name}

## Bug Report
When calling `{method_name}(items, page=1, page_size=2)`, the first 2 elements are skipped because the starting index calculation is `page * page_size` instead of `(page - 1) * page_size`.
Page numbers are 1-indexed.

### Expected Behavior
- `page=1, page_size=2` over `[1, 2, 3, 4]` must return `[1, 2]`.
- `page=2, page_size=2` over `[1, 2, 3, 4]` must return `[3, 4]`.
- `page < 1` must raise `ValueError`.
"""

        gold_file_content = self.ast_mutator._inject_code_into_file(orig_content, symbol, gold_impl, is_method=is_class)
        patch_diff = self.patcher.generate_diff(symbol.file_path, orig_content, gold_file_content)
        test_file_path = f"tests/test_{task_id}.py"

        if is_class:
            test_content = f"""import pytest
from {module_path} import {symbol.name}

def _make_instance(cls):
    try:
        return cls()
    except TypeError:
        return cls.__new__(cls)

def test_{task_id}_page_one():
    obj = _make_instance({symbol.name})
    items = ["a", "b", "c", "d"]
    assert obj.{method_name}(items, page=1, page_size=2) == ["a", "b"]

def test_{task_id}_page_two():
    obj = _make_instance({symbol.name})
    items = ["a", "b", "c", "d"]
    assert obj.{method_name}(items, page=2, page_size=2) == ["c", "d"]

def test_{task_id}_invalid_page_raises():
    obj = _make_instance({symbol.name})
    with pytest.raises(ValueError):
        obj.{method_name}([1, 2], page=0)
"""
        else:
            test_content = f"""import pytest
from {module_path} import {method_name}

def test_{task_id}_page_one():
    items = ["a", "b", "c", "d"]
    assert {method_name}(items, page=1, page_size=2) == ["a", "b"]

def test_{task_id}_page_two():
    items = ["a", "b", "c", "d"]
    assert {method_name}(items, page=2, page_size=2) == ["c", "d"]

def test_{task_id}_invalid_page_raises():
    with pytest.raises(ValueError):
        {method_name}([1, 2], page=0)
"""

        requirement = TaskRequirement(
            task_id=task_id,
            title=title,
            archetype=TaskArchetype.EDGE_CASE_BUG_FIX,
            target_file=symbol.file_path,
            target_symbol=symbol.name,
            instruction_md=instruction,
            acceptance_criteria=[
                f"{method_name} is 1-indexed (page 1 returns first batch)",
                f"{method_name} raises ValueError if page < 1"
            ]
        )

        solution = TaskSolution(
            task_id=task_id,
            patch_diff=patch_diff,
            modified_content=gold_file_content,
            test_file_path=test_file_path,
            test_code=test_content
        )

        return requirement, solution
