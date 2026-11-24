from enum import Enum
from typing import List, Optional, Dict, Any
from pydantic import BaseModel, Field

class TaskArchetype(str, Enum):
    FEATURE_ADDITION = "feature_addition"
    EDGE_CASE_BUG_FIX = "edge_case_bug_fix"
    DATA_VALIDATION = "data_validation"
    PERF_OPTIMIZATION = "perf_optimization"

class CodeSymbol(BaseModel):
    file_path: str
    symbol_type: str  # "class", "function", "method"
    name: str
    line_start: int
    line_end: int
    docstring: Optional[str] = None
    code_snippet: str
    complexity_score: int = 1

class TaskRequirement(BaseModel):
    task_id: str
    title: str
    archetype: TaskArchetype
    target_file: str
    target_symbol: str
    instruction_md: str
    acceptance_criteria: List[str]

class TaskSolution(BaseModel):
    task_id: str
    patch_diff: str
    modified_content: str
    test_file_path: str
    test_code: str

class ValidationStepResult(BaseModel):
    step_name: str
    passed: bool
    exit_code: int
    stdout: str
    stderr: str
    execution_time_sec: float

class ValidationMatrixReport(BaseModel):
    task_id: str
    pre_check: ValidationStepResult      # Must be PASS
    post_check: ValidationStepResult     # Must be PASS
    revert_check: ValidationStepResult   # Must be FAIL (Proof of validity)
    is_valid: bool
    verdict_summary: str

class TaskPackage(BaseModel):
    task_id: str
    archetype: TaskArchetype
    target_repo: str
    base_commit: str
    instruction_md: str
    patch_diff: str
    test_code: str
    test_file_path: str
    validation_report: ValidationMatrixReport
    metadata: Dict[str, Any] = Field(default_factory=dict)
