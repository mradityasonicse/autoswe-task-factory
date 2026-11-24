import ast
from typing import List
from pydantic import BaseModel

class LintViolation(BaseModel):
    category: str
    message: str
    line: int

class ArchitectureReport(BaseModel):
    clean_score: int  # 0 to 100
    violations: List[LintViolation]
    coupling_status: str

class ArchitectureLinter:
    """Software Engineering Skill: Clean Architecture, Decoupling & Modular Linter."""

    MAX_CLASS_LINES = 150
    MAX_METHOD_PARAMS = 5

    def check_architecture(self, code_str: str) -> ArchitectureReport:
        violations: List[LintViolation] = []
        try:
            tree = ast.parse(code_str)
        except Exception:
            return ArchitectureReport(clean_score=0, violations=[], coupling_status="UNPARSABLE")

        lines = code_str.splitlines()

        for node in ast.walk(tree):
            if isinstance(node, ast.ClassDef):
                start = node.lineno
                end = getattr(node, 'end_lineno', start)
                length = end - start
                if length > self.MAX_CLASS_LINES:
                    violations.append(LintViolation(
                        category="SRP_VIOLATION",
                        message=f"Class '{node.name}' exceeds {self.MAX_CLASS_LINES} lines ({length} lines). Consider splitting responsibilities.",
                        line=start
                    ))

            elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                # Check parameters count
                params_count = len(node.args.args)
                if params_count > self.MAX_METHOD_PARAMS:
                    violations.append(LintViolation(
                        category="TOO_MANY_PARAMETERS",
                        message=f"Method '{node.name}' takes {params_count} parameters (max recommended: {self.MAX_METHOD_PARAMS}). Use a DTO/dataclass.",
                        line=node.lineno
                    ))

        clean_score = max(0, 100 - (len(violations) * 15))
        coupling = "LOOSE_COUPLING (GOOD)" if len(violations) == 0 else "TIGHT_COUPLING (NEEDS REFACTOR)"

        return ArchitectureReport(
            clean_score=clean_score,
            violations=violations,
            coupling_status=coupling
        )
