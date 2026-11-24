import ast
from typing import List, Dict, Any
from pydantic import BaseModel

class TypingInspectionResult(BaseModel):
    total_functions: int
    functions_with_return_type: int
    type_coverage_percentage: float
    missing_annotations: List[str]

class TypeContractGuard:
    """Software Engineering Skill: Static Type Contract & PEP 484 Enforcement."""

    def inspect_typing(self, code_str: str) -> TypingInspectionResult:
        try:
            tree = ast.parse(code_str)
        except Exception:
            return TypingInspectionResult(total_functions=0, functions_with_return_type=0, type_coverage_percentage=0.0, missing_annotations=[])

        total = 0
        with_return = 0
        missing = []

        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                if node.name.startswith("__") and node.name.endswith("__"):
                    continue
                total += 1
                if node.returns is not None:
                    with_return += 1
                else:
                    missing.append(f"{node.name} (line {node.lineno})")

        coverage = (with_return / total * 100.0) if total > 0 else 100.0
        return TypingInspectionResult(
            total_functions=total,
            functions_with_return_type=with_return,
            type_coverage_percentage=round(coverage, 1),
            missing_annotations=missing
        )
