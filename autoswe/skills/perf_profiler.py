import time
import ast
from typing import Dict, Any, List
from pydantic import BaseModel

class ProfilerReport(BaseModel):
    cyclomatic_complexity: int
    nested_loop_depth: int
    estimated_time_complexity: str  # O(1), O(N), O(N^2)
    optimization_suggestions: List[str]

class PerformanceProfiler:
    """Software Engineering Skill: Algorithmic & Complexity Profiler."""

    def profile_ast(self, code_str: str) -> ProfilerReport:
        try:
            tree = ast.parse(code_str)
        except Exception:
            return ProfilerReport(
                cyclomatic_complexity=1,
                nested_loop_depth=0,
                estimated_time_complexity="Unknown",
                optimization_suggestions=["Fix syntax errors to profile complexity."]
            )

        max_loop_depth = 0
        complexity = 1
        suggestions = []

        for node in ast.walk(tree):
            if isinstance(node, (ast.If, ast.While, ast.For, ast.ExceptHandler, ast.With)):
                complexity += 1

            if isinstance(node, (ast.For, ast.While)):
                depth = self._get_loop_depth(node)
                if depth > max_loop_depth:
                    max_loop_depth = depth

        if max_loop_depth >= 2:
            time_complexity = f"O(N^{max_loop_depth}) [Quadratic/Polynomial]"
            suggestions.append("Nested loops detected. Consider dictionary lookup or set hashing to reduce to O(N).")
        elif max_loop_depth == 1:
            time_complexity = "O(N) [Linear]"
        else:
            time_complexity = "O(1) [Constant Time]"

        if complexity > 10:
            suggestions.append("High cyclomatic complexity (>10). Decompose method into smaller single-responsibility helpers.")

        return ProfilerReport(
            cyclomatic_complexity=complexity,
            nested_loop_depth=max_loop_depth,
            estimated_time_complexity=time_complexity,
            optimization_suggestions=suggestions
        )

    def _get_loop_depth(self, node: ast.AST, current: int = 1) -> int:
        max_child = current
        for child in ast.iter_child_nodes(node):
            if isinstance(child, (ast.For, ast.While)):
                depth = self._get_loop_depth(child, current + 1)
                if depth > max_child:
                    max_child = depth
            else:
                depth = self._get_loop_depth(child, current)
                if depth > max_child:
                    max_child = depth
        return max_child
