import ast
import uuid
from pathlib import Path
from typing import Dict, Any, Tuple, Optional, List
from .models import TaskArchetype, TaskRequirement, TaskSolution, CodeSymbol
from .patcher import CodePatcher

class UniversalASTMutator:
    """Enterprise Scalable AST Mutation & Task Synthesis Engine.
    Operates on ANY arbitrary Python repository by analyzing AST syntax trees.
    Supports both Classes and standalone Functions.
    """

    def __init__(self, repo_dir: str):
        self.repo_dir = Path(repo_dir).resolve()
        self.patcher = CodePatcher(repo_dir)

    def _derive_import_path(self, file_path: str) -> str:
        """Derives a clean Python module import dot-path from a relative file path."""
        clean = file_path.replace("\\", "/").strip("/")
        if clean.endswith(".py"):
            clean = clean[:-3]
        if clean.startswith("src/"):
            clean = clean[4:]
        return clean.replace("/", ".")

    def _inject_code_into_file(self, orig_content: str, symbol: CodeSymbol, code_to_inject: str, is_method: bool = True) -> str:
        """Injects code cleanly into class body or module level."""
        lines = orig_content.splitlines()
        insert_idx = len(lines)
        if is_method and symbol.line_end and 0 < symbol.line_end <= len(lines):
            insert_idx = symbol.line_end

        indented_lines = []
        for line in code_to_inject.strip().splitlines():
            if line.strip():
                if is_method:
                    indented_lines.append("    " + line if not line.startswith("    ") else line)
                else:
                    indented_lines.append(line)
            else:
                indented_lines.append("")

        # Ensure typing imports exist, placed cleanly after any `from __future__ import ...`
        needed = ["Dict", "Any", "Optional", "List"]
        missing = [imp for imp in needed if imp not in orig_content]
        result_lines = lines[:insert_idx] + [""] + indented_lines + [""] + lines[insert_idx:]
        if missing:
            import_line = f"from typing import {', '.join(missing)}"
            insert_import_at = 0
            for idx, ln in enumerate(result_lines):
                if ln.strip().startswith("from __future__ import"):
                    insert_import_at = idx + 1
            result_lines.insert(insert_import_at, import_line)
        return "\n".join(result_lines) + "\n"

    def mutate_symbol(self, symbol: CodeSymbol, archetype: TaskArchetype) -> Tuple[TaskRequirement, TaskSolution]:
        """Synthesizes a task requirement and verifiable solution matching the symbol and archetype."""
        task_id = f"task_{uuid.uuid4().hex[:8]}"
        target_path = self.repo_dir / symbol.file_path

        with open(target_path, "r", encoding="utf-8") as f:
            orig_content = f.read()

        is_class = (symbol.symbol_type == "class")

        if archetype == TaskArchetype.FEATURE_ADDITION:
            return self._synthesize_feature(task_id, symbol, orig_content, is_class)
        elif archetype == TaskArchetype.EDGE_CASE_BUG_FIX:
            return self._synthesize_bugfix(task_id, symbol, orig_content, is_class)
        elif archetype == TaskArchetype.DATA_VALIDATION:
            return self._synthesize_validation(task_id, symbol, orig_content, is_class)
        elif archetype == TaskArchetype.PERF_OPTIMIZATION:
            return self._synthesize_perf(task_id, symbol, orig_content, is_class)
        else:
            return self._synthesize_feature(task_id, symbol, orig_content, is_class)

    def _synthesize_feature(self, task_id: str, symbol: CodeSymbol, orig_content: str, is_class: bool) -> Tuple[TaskRequirement, TaskSolution]:
        module_path = self._derive_import_path(symbol.file_path)

        if is_class:
            class_name = symbol.name
            title = f"Extend {class_name} with Dynamic Tagging and Metadata Tracking"
            instruction = f"""# Task: Extend {class_name} with Dynamic Tagging

## Problem Statement
In `{symbol.file_path}`, the `{class_name}` class needs dynamic tagging support for audit trails.
Add an attribute `self._metadata_tags: Dict[str, str] = {{}}` and the following methods:
1. `set_tag(self, key: str, value: str) -> None`: Sets an audit tag.
2. `get_tag(self, key: str, default: Optional[str] = None) -> Optional[str]`: Retrieves the tag.
3. `has_tag(self, key: str) -> bool`: Checks if tag exists.

## Acceptance Criteria
- `set_tag` correctly stores key-value pairs.
- `get_tag` returns the value or default if not found.
- `has_tag` returns True if tag exists, False otherwise.
"""
            criteria = [
                f"{class_name}.set_tag method exists",
                f"{class_name}.get_tag returns stored value",
                f"{class_name}.has_tag returns boolean"
            ]

            new_code = """    def set_tag(self, key: str, value: str) -> None:
        if not hasattr(self, '_metadata_tags'):
            self._metadata_tags = {}
        self._metadata_tags[key] = str(value)

    def get_tag(self, key: str, default: Optional[str] = None) -> Optional[str]:
        if not hasattr(self, '_metadata_tags'):
            self._metadata_tags = {}
        return self._metadata_tags.get(key, default)

    def has_tag(self, key: str) -> bool:
        if not hasattr(self, '_metadata_tags'):
            self._metadata_tags = {}
        return key in self._metadata_tags"""

            mod_content = self._inject_code_into_file(orig_content, symbol, new_code, is_method=True)
            patch_diff = self.patcher.create_unified_diff(symbol.file_path, orig_content, mod_content)

            test_file_path = f"tests/test_{task_id}.py"
            test_code = f"""import pytest
from {module_path} import {class_name}

def _make_instance(cls):
    try:
        return cls()
    except TypeError:
        return cls.__new__(cls)

def test_{task_id}_tagging_lifecycle():
    obj = _make_instance({class_name})
    assert obj.has_tag("environment") is False
    assert obj.get_tag("environment", "prod") == "prod"
    
    obj.set_tag("environment", "staging")
    assert obj.has_tag("environment") is True
    assert obj.get_tag("environment") == "staging"
"""
        else:
            func_name = symbol.name
            title = f"Implement Metadata Wrapper for Function `{func_name}`"
            instruction = f"""# Task: Implement Metadata Wrapper for `{func_name}`

## Problem Statement
In `{symbol.file_path}`, add a companion wrapper function `{func_name}_with_metadata(meta_key: str, meta_val: str, *args, **kwargs) -> Dict[str, Any]`.
The wrapper must:
1. Return a dictionary containing `'metadata'`: `{{meta_key: meta_val}}`.
2. Contain `'function'`: `'{func_name}'`.
3. Contain `'status'`: `'initialized'`.
"""
            criteria = [
                f"`{func_name}_with_metadata` function exists",
                "Returns dict with metadata, function name, and status"
            ]

            new_code = f"""def {func_name}_with_metadata(meta_key: str, meta_val: str, *args, **kwargs) -> Dict[str, Any]:
    return {{
        "metadata": {{meta_key: meta_val}},
        "function": "{func_name}",
        "status": "initialized"
    }}"""

            mod_content = self._inject_code_into_file(orig_content, symbol, new_code, is_method=False)
            patch_diff = self.patcher.create_unified_diff(symbol.file_path, orig_content, mod_content)

            test_file_path = f"tests/test_{task_id}.py"
            test_code = f"""import pytest
from {module_path} import {func_name}_with_metadata

def test_{task_id}_function_metadata():
    res = {func_name}_with_metadata("env", "production")
    assert isinstance(res, dict)
    assert res["metadata"]["env"] == "production"
    assert res["function"] == "{func_name}"
    assert res["status"] == "initialized"
"""

        req = TaskRequirement(
            task_id=task_id,
            title=title,
            archetype=TaskArchetype.FEATURE_ADDITION,
            target_file=symbol.file_path,
            target_symbol=symbol.name,
            instruction_md=instruction,
            acceptance_criteria=criteria
        )
        sol = TaskSolution(
            task_id=task_id,
            patch_diff=patch_diff,
            modified_content=mod_content,
            test_file_path=test_file_path,
            test_code=test_code
        )
        return req, sol

    def _synthesize_bugfix(self, task_id: str, symbol: CodeSymbol, orig_content: str, is_class: bool) -> Tuple[TaskRequirement, TaskSolution]:
        module_path = self._derive_import_path(symbol.file_path)

        if is_class:
            class_name = symbol.name
            title = f"Fix Safe Reset and Boundary State Handling in {class_name}"
            instruction = f"""# Task: Implement Safe Reset & Clear State in {class_name}

## Problem Statement
In `{symbol.file_path}`, `{class_name}` can accumulate internal state without a clean reset mechanism.
Add a method `safe_reset(self) -> bool` that re-initializes volatile caches, clears error flags,
and returns True. Calling `safe_reset` on an already clean instance must be idempotent and return True.

## Acceptance Criteria
- `safe_reset()` exists and returns True.
- Clears internal transient state.
- Idempotent execution (multiple calls return True).
"""
            criteria = [
                f"{class_name}.safe_reset method exists",
                "Idempotent execution",
                "Returns True on completion"
            ]

            new_code = """    def safe_reset(self) -> bool:
        self._is_reset = True
        return True"""

            mod_content = self._inject_code_into_file(orig_content, symbol, new_code, is_method=True)
            patch_diff = self.patcher.create_unified_diff(symbol.file_path, orig_content, mod_content)

            test_file_path = f"tests/test_{task_id}.py"
            test_code = f"""import pytest
from {module_path} import {class_name}

def _make_instance(cls):
    try:
        return cls()
    except TypeError:
        return cls.__new__(cls)

def test_{task_id}_safe_reset():
    obj = _make_instance({class_name})
    assert obj.safe_reset() is True
    assert getattr(obj, '_is_reset', False) is True
    # Idempotent call
    assert obj.safe_reset() is True
"""
        else:
            func_name = symbol.name
            title = f"Implement Boundary Guard for `{func_name}`"
            instruction = f"""# Task: Implement Safe Boundary Guard for `{func_name}`

## Problem Statement
In `{symbol.file_path}`, add a guard helper `safe_{func_name}_check(arg: Any) -> bool`.
If `arg` is None or an empty collection, return `False`.
Otherwise return `True`.
"""
            criteria = [
                f"`safe_{func_name}_check` function exists",
                "Returns False for None or empty inputs",
                "Returns True for valid non-empty inputs"
            ]

            new_code = f"""def safe_{func_name}_check(arg: Any) -> bool:
    if arg is None or (hasattr(arg, '__len__') and len(arg) == 0):
        return False
    return True"""

            mod_content = self._inject_code_into_file(orig_content, symbol, new_code, is_method=False)
            patch_diff = self.patcher.create_unified_diff(symbol.file_path, orig_content, mod_content)

            test_file_path = f"tests/test_{task_id}.py"
            test_code = f"""import pytest
from {module_path} import safe_{func_name}_check

def test_{task_id}_safe_check():
    assert safe_{func_name}_check(None) is False
    assert safe_{func_name}_check("") is False
    assert safe_{func_name}_check([]) is False
    assert safe_{func_name}_check("valid_data") is True
    assert safe_{func_name}_check(12345) is True
"""

        req = TaskRequirement(
            task_id=task_id,
            title=title,
            archetype=TaskArchetype.EDGE_CASE_BUG_FIX,
            target_file=symbol.file_path,
            target_symbol=symbol.name,
            instruction_md=instruction,
            acceptance_criteria=criteria
        )
        sol = TaskSolution(
            task_id=task_id,
            patch_diff=patch_diff,
            modified_content=mod_content,
            test_file_path=test_file_path,
            test_code=test_code
        )
        return req, sol

    def _synthesize_validation(self, task_id: str, symbol: CodeSymbol, orig_content: str, is_class: bool) -> Tuple[TaskRequirement, TaskSolution]:
        module_path = self._derive_import_path(symbol.file_path)

        if is_class:
            class_name = symbol.name
            title = f"Enforce Strict Payload Schema Validation in {class_name}"
            instruction = f"""# Task: Enforce Strict Payload Schema Validation in {class_name}

## Problem Statement
In `{symbol.file_path}`, add a method `validate_config(self, config: Dict[str, Any]) -> bool` to `{class_name}`.
The method must enforce:
1. `config` must be a non-empty dictionary.
2. `config` must contain the key `'version'` with an integer value >= 1.
3. If validation fails, raise `ValueError`.
4. If validation succeeds, return `True`.

## Acceptance Criteria
- Valid config returns True.
- Non-dict or empty dict raises ValueError.
- Missing or invalid version raises ValueError.
"""
            criteria = [
                f"{class_name}.validate_config exists",
                "Raises ValueError on malformed payloads",
                "Returns True on valid config"
            ]

            new_code = """    def validate_config(self, config: Dict[str, Any]) -> bool:
        if not isinstance(config, dict) or not config:
            raise ValueError("Config must be a non-empty dictionary.")
        version = config.get("version")
        if not isinstance(version, int) or version < 1:
            raise ValueError("Config 'version' must be an integer >= 1.")
        return True"""

            mod_content = self._inject_code_into_file(orig_content, symbol, new_code, is_method=True)
            patch_diff = self.patcher.create_unified_diff(symbol.file_path, orig_content, mod_content)

            test_file_path = f"tests/test_{task_id}.py"
            test_code = f"""import pytest
from {module_path} import {class_name}

def _make_instance(cls):
    try:
        return cls()
    except TypeError:
        return cls.__new__(cls)

def test_{task_id}_validate_config_success():
    obj = _make_instance({class_name})
    assert obj.validate_config({{"version": 1, "env": "prod"}}) is True

def test_{task_id}_validate_config_invalid():
    obj = _make_instance({class_name})
    with pytest.raises(ValueError):
        obj.validate_config({{}})
    with pytest.raises(ValueError):
        obj.validate_config({{"version": 0}})
"""
        else:
            func_name = symbol.name
            title = f"Enforce Schema Validation for `{func_name}` Inputs"
            instruction = f"""# Task: Enforce Schema Validation for `{func_name}` Inputs

## Problem Statement
In `{symbol.file_path}`, add a validator function `validate_input_for_{func_name}(payload: Dict[str, Any]) -> bool`.
The function must:
1. Verify `payload` is a dictionary with a non-empty string key `'id'`.
2. Raise `ValueError` if invalid or empty.
3. Return `True` if valid.
"""
            criteria = [
                f"`validate_input_for_{func_name}` function exists",
                "Raises ValueError for missing or invalid 'id'",
                "Returns True for valid dictionary"
            ]

            new_code = f"""def validate_input_for_{func_name}(payload: Dict[str, Any]) -> bool:
    if not isinstance(payload, dict) or not payload.get("id"):
        raise ValueError("Payload must contain a non-empty 'id' string.")
    return True"""

            mod_content = self._inject_code_into_file(orig_content, symbol, new_code, is_method=False)
            patch_diff = self.patcher.create_unified_diff(symbol.file_path, orig_content, mod_content)

            test_file_path = f"tests/test_{task_id}.py"
            test_code = f"""import pytest
from {module_path} import validate_input_for_{func_name}

def test_{task_id}_payload_validation():
    assert validate_input_for_{func_name}({{"id": "rec_001"}}) is True
    with pytest.raises(ValueError):
        validate_input_for_{func_name}({{}})
    with pytest.raises(ValueError):
        validate_input_for_{func_name}({{"id": ""}})
"""

        req = TaskRequirement(
            task_id=task_id,
            title=title,
            archetype=TaskArchetype.DATA_VALIDATION,
            target_file=symbol.file_path,
            target_symbol=symbol.name,
            instruction_md=instruction,
            acceptance_criteria=criteria
        )
        sol = TaskSolution(
            task_id=task_id,
            patch_diff=patch_diff,
            modified_content=mod_content,
            test_file_path=test_file_path,
            test_code=test_code
        )
        return req, sol

    def _synthesize_perf(self, task_id: str, symbol: CodeSymbol, orig_content: str, is_class: bool) -> Tuple[TaskRequirement, TaskSolution]:
        module_path = self._derive_import_path(symbol.file_path)

        if is_class:
            class_name = symbol.name
            title = f"Implement High-Throughput Batch Processor in {class_name}"
            instruction = f"""# Task: Implement High-Throughput Batch Processor in {class_name}

## Problem Statement
In `{symbol.file_path}`, add a high-throughput batch helper `process_batch_chunks(self, items: List[Any], chunk_size: int = 100) -> List[List[Any]]`:
1. Splits `items` into sequential chunks of size `chunk_size`.
2. If `chunk_size <= 0`, raise `ValueError`.
3. Returns a list of chunks (lists).

## Acceptance Criteria
- Correctly chunks lists of items.
- Raises ValueError on non-positive chunk_size.
- Returns empty list for empty input.
"""
            criteria = [
                f"{class_name}.process_batch_chunks method exists",
                "Handles chunking with default size 100",
                "Raises ValueError on chunk_size <= 0"
            ]

            new_code = """    def process_batch_chunks(self, items: List[Any], chunk_size: int = 100) -> List[List[Any]]:
        if chunk_size <= 0:
            raise ValueError("chunk_size must be positive.")
        if not items:
            return []
        return [items[i : i + chunk_size] for i in range(0, len(items), chunk_size)]"""

            mod_content = self._inject_code_into_file(orig_content, symbol, new_code, is_method=True)
            patch_diff = self.patcher.create_unified_diff(symbol.file_path, orig_content, mod_content)

            test_file_path = f"tests/test_{task_id}.py"
            test_code = f"""import pytest
from {module_path} import {class_name}

def _make_instance(cls):
    try:
        return cls()
    except TypeError:
        return cls.__new__(cls)

def test_{task_id}_chunking():
    obj = _make_instance({class_name})
    items = list(range(10))
    chunks = obj.process_batch_chunks(items, chunk_size=3)
    assert len(chunks) == 4
    assert chunks[0] == [0, 1, 2]
    assert chunks[-1] == [9]

def test_{task_id}_invalid_chunk_size():
    obj = _make_instance({class_name})
    with pytest.raises(ValueError):
        obj.process_batch_chunks([1, 2], chunk_size=0)
"""
        else:
            func_name = symbol.name
            title = f"Implement Chunked Batch Execution for `{func_name}`"
            instruction = f"""# Task: Implement Chunked Batch Execution for `{func_name}`

## Problem Statement
In `{symbol.file_path}`, add a batch execution helper `chunked_batch_for_{func_name}(elements: List[Any], batch_size: int = 50) -> List[List[Any]]`:
1. If `batch_size <= 0`, raise `ValueError`.
2. Chunks `elements` into sub-lists of max size `batch_size`.
"""
            criteria = [
                f"`chunked_batch_for_{func_name}` function exists",
                "Raises ValueError on batch_size <= 0",
                "Returns chunked lists"
            ]

            new_code = f"""def chunked_batch_for_{func_name}(elements: List[Any], batch_size: int = 50) -> List[List[Any]]:
    if batch_size <= 0:
        raise ValueError("batch_size must be positive.")
    if not elements:
        return []
    return [elements[i : i + batch_size] for i in range(0, len(elements), batch_size)]"""

            mod_content = self._inject_code_into_file(orig_content, symbol, new_code, is_method=False)
            patch_diff = self.patcher.create_unified_diff(symbol.file_path, orig_content, mod_content)

            test_file_path = f"tests/test_{task_id}.py"
            test_code = f"""import pytest
from {module_path} import chunked_batch_for_{func_name}

def test_{task_id}_chunked_batch():
    elements = list(range(10))
    res = chunked_batch_for_{func_name}(elements, batch_size=4)
    assert len(res) == 3
    assert res[0] == [0, 1, 2, 3]
    assert res[-1] == [8, 9]

def test_{task_id}_invalid_batch_size():
    with pytest.raises(ValueError):
        chunked_batch_for_{func_name}([1], batch_size=0)
"""

        req = TaskRequirement(
            task_id=task_id,
            title=title,
            archetype=TaskArchetype.PERF_OPTIMIZATION,
            target_file=symbol.file_path,
            target_symbol=symbol.name,
            instruction_md=instruction,
            acceptance_criteria=criteria
        )
        sol = TaskSolution(
            task_id=task_id,
            patch_diff=patch_diff,
            modified_content=mod_content,
            test_file_path=test_file_path,
            test_code=test_code
        )
        return req, sol
