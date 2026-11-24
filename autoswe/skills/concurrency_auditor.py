"""Concurrency, Race Conditions & Thread Safety Auditor Skill."""
import ast
from typing import List
from pydantic import BaseModel

class ConcurrencyFinding(BaseModel):
    issue: str
    severity: str
    recommendation: str

class ConcurrencyAuditor:
    """Software Engineering Skill: Concurrency & Thread-Safety Specialist."""

    @classmethod
    def audit_concurrency(cls, code_str: str) -> List[ConcurrencyFinding]:
        findings = []
        try:
            tree = ast.parse(code_str)
        except Exception:
            return findings

        has_global_mutation = False
        has_locks = False

        for node in ast.walk(tree):
            if isinstance(node, ast.Global):
                has_global_mutation = True
            elif isinstance(node, ast.With):
                for item in node.items:
                    if isinstance(item.context_expr, ast.Name) and "lock" in item.context_expr.id.lower():
                        has_locks = True

        if has_global_mutation and not has_locks:
            findings.append(ConcurrencyFinding(
                issue="UNSYNCHRONIZED_GLOBAL_MUTATION",
                severity="HIGH",
                recommendation="Protect global state mutations with threading.Lock() or asyncio.Lock() to prevent race conditions."
            ))

        return findings
