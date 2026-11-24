import ast
import os
from pathlib import Path
from typing import List, Dict, Any
from .models import CodeSymbol

class ASTScanner:
    """Parses a target repository codebase using Python AST to find task candidates."""

    def __init__(self, repo_dir: str):
        self.repo_dir = Path(repo_dir).resolve()
        if not self.repo_dir.exists() or not self.repo_dir.is_dir():
            raise ValueError(f"Invalid repository directory: {repo_dir}")

    def scan(self) -> List[CodeSymbol]:
        symbols: List[CodeSymbol] = []
        
        for root, dirs, files in os.walk(self.repo_dir):
            # Skip hidden dirs, virtualenvs, tests, and git
            dirs[:] = [d for d in dirs if not d.startswith('.') and d not in ('venv', 'env', '__pycache__', 'tests')]
            
            for f in files:
                if f.endswith('.py') and not f.startswith('test_'):
                    abs_path = Path(root) / f
                    rel_path = abs_path.relative_to(self.repo_dir).as_posix()
                    file_symbols = self._parse_file(abs_path, rel_path)
                    symbols.extend(file_symbols)

        return symbols

    def _parse_file(self, abs_path: Path, rel_path: str) -> List[CodeSymbol]:
        symbols: List[CodeSymbol] = []
        try:
            with open(abs_path, 'r', encoding='utf-8') as src:
                content = src.read()
                lines = content.splitlines()
                tree = ast.parse(content, filename=str(abs_path))
        except Exception:
            return symbols

        for node in ast.walk(tree):
            if isinstance(node, ast.ClassDef):
                doc = ast.get_docstring(node)
                start = node.lineno
                end = getattr(node, 'end_lineno', start)
                snippet = "\n".join(lines[start - 1 : end])
                complexity = self._calculate_complexity(node)
                symbols.append(CodeSymbol(
                    file_path=rel_path,
                    symbol_type="class",
                    name=node.name,
                    line_start=start,
                    line_end=end,
                    docstring=doc,
                    code_snippet=snippet,
                    complexity_score=complexity
                ))

            elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                # Ignore dunder methods except __init__
                if node.name.startswith('__') and not node.name.endswith('__'):
                    continue
                doc = ast.get_docstring(node)
                start = node.lineno
                end = getattr(node, 'end_lineno', start)
                snippet = "\n".join(lines[start - 1 : end])
                complexity = self._calculate_complexity(node)
                symbols.append(CodeSymbol(
                    file_path=rel_path,
                    symbol_type="function",
                    name=node.name,
                    line_start=start,
                    line_end=end,
                    docstring=doc,
                    code_snippet=snippet,
                    complexity_score=complexity
                ))

        return symbols

    def _calculate_complexity(self, node: ast.AST) -> int:
        """Calculates basic cyclomatic complexity (branches + 1)."""
        branches = 1
        for child in ast.walk(node):
            if isinstance(child, (ast.If, ast.For, ast.While, ast.ExceptHandler, ast.With)):
                branches += 1
            elif isinstance(child, ast.BoolOp):
                branches += len(child.values) - 1
        return branches
