"""Code Refactoring & Technical Debt Remediation Skill."""
import ast
from typing import List, Dict, Any
from pydantic import BaseModel

class CodeSmell(BaseModel):
    smell_type: str  # Long Method, God Class, Deep Nesting
    target_name: str
    line: int
    refactoring_pattern: str

class RefactorEngine:
    """Software Engineering Skill: Technical Debt & Martin Fowler Refactoring Engine."""

    @classmethod
    def detect_code_smells(cls, code_str: str) -> List[CodeSmell]:
        smells = []
        try:
            tree = ast.parse(code_str)
        except Exception:
            return smells

        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                length = (getattr(node, 'end_lineno', node.lineno) - node.lineno)
                if length > 35:
                    smells.append(CodeSmell(
                        smell_type="LONG_METHOD",
                        target_name=node.name,
                        line=node.lineno,
                        refactoring_pattern="Extract Method (break into cohesive helper sub-routines)"
                    ))
            elif isinstance(node, ast.ClassDef):
                methods = [n for n in node.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))]
                if len(methods) > 12:
                    smells.append(CodeSmell(
                        smell_type="GOD_CLASS",
                        target_name=node.name,
                        line=node.lineno,
                        refactoring_pattern="Extract Class / Facade Pattern (split into domain aggregates)"
                    ))

        return smells
