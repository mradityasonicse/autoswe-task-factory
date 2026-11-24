import os
import re
import uuid
import subprocess
from pathlib import Path
from typing import Dict, Any, List, Optional, Tuple
from dataclasses import dataclass

@dataclass
class PolyglotSymbol:
    name: str
    symbol_type: str  # "function" or "class" or "struct"
    file_path: str
    line_number: int
    language: str  # "typescript", "javascript", "go"

class PolyglotEngine:
    """Multi-Language Task Synthesizer & Environment Detector.
    Supports Polyglot SWE-bench benchmarks for TypeScript, JavaScript, and Go repositories.
    """

    def __init__(self, repo_dir: str):
        self.repo_dir = Path(repo_dir).resolve()

    def detect_languages(self) -> List[str]:
        """Detects languages present in repository."""
        languages = []
        if (self.repo_dir / "package.json").exists() or list(self.repo_dir.rglob("*.ts")) or list(self.repo_dir.rglob("*.js")):
            if list(self.repo_dir.rglob("*.ts")):
                languages.append("typescript")
            if list(self.repo_dir.rglob("*.js")):
                languages.append("javascript")
        if (self.repo_dir / "go.mod").exists() or list(self.repo_dir.rglob("*.go")):
            languages.append("go")
        if (self.repo_dir / "pyproject.toml").exists() or list(self.repo_dir.rglob("*.py")):
            languages.append("python")
        return list(set(languages))

    def scan_polyglot_symbols(self, max_symbols: int = 15) -> List[PolyglotSymbol]:
        """Extracts functions and classes/structs from JS, TS, and Go files."""
        symbols: List[PolyglotSymbol] = []

        # Scan TS / JS
        for ext in ["*.ts", "*.js"]:
            for f in self.repo_dir.rglob(ext):
                if any(p in f.parts for p in ["node_modules", "dist", "build", ".git"]):
                    continue
                try:
                    with open(f, "r", encoding="utf-8", errors="ignore") as fp:
                        lines = fp.readlines()
                    for idx, line in enumerate(lines):
                        # Match export function / class
                        fn_match = re.search(r"export\s+(?:async\s+)?function\s+([a-zA-Z0-9_]+)", line)
                        if fn_match:
                            symbols.append(PolyglotSymbol(
                                name=fn_match.group(1),
                                symbol_type="function",
                                file_path=str(f.relative_to(self.repo_dir)).replace("\\", "/"),
                                line_number=idx + 1,
                                language="typescript" if f.suffix == ".ts" else "javascript"
                            ))
                        cls_match = re.search(r"export\s+class\s+([a-zA-Z0-9_]+)", line)
                        if cls_match:
                            symbols.append(PolyglotSymbol(
                                name=cls_match.group(1),
                                symbol_type="class",
                                file_path=str(f.relative_to(self.repo_dir)).replace("\\", "/"),
                                line_number=idx + 1,
                                language="typescript" if f.suffix == ".ts" else "javascript"
                            ))
                except Exception:
                    pass

        # Scan Go
        for f in self.repo_dir.rglob("*.go"):
            if any(p in f.parts for p in ["vendor", ".git"]):
                continue
            try:
                with open(f, "r", encoding="utf-8", errors="ignore") as fp:
                    lines = fp.readlines()
                for idx, line in enumerate(lines):
                    go_fn = re.search(r"^func\s+([A-Z][a-zA-Z0-9_]*)\s*\(", line)
                    if go_fn:
                        symbols.append(PolyglotSymbol(
                            name=go_fn.group(1),
                            symbol_type="function",
                            file_path=str(f.relative_to(self.repo_dir)).replace("\\", "/"),
                            line_number=idx + 1,
                            language="go"
                        ))
            except Exception:
                pass

        return symbols[:max_symbols]

    def synthesize_ts_task(self, symbol: PolyglotSymbol) -> Dict[str, Any]:
        """Synthesizes a TypeScript benchmark task with Jest/Vitest test suite."""
        task_id = f"ts_{uuid.uuid4().hex[:8]}"
        title = f"Extend {symbol.name} with Strict Input Normalization"
        instruction = f"""# Task #{task_id}: Strict Normalization for {symbol.name}

## Requirements
In `{symbol.file_path}`, enhance `{symbol.name}` to support payload normalization:
1. Export a helper `normalizePayload(input: Record<string, unknown>): Record<string, unknown>`.
2. Trim string values and convert keys to lowerCamelCase.
3. Throw a `TypeError` if input is null or undefined.
"""
        test_file = f"tests/{task_id}.test.ts"
        test_code = f"""import {{ normalizePayload }} from '../{symbol.file_path.replace('.ts', '')}';

describe('{task_id} normalization suite', () => {{
    it('normalizes valid records', () => {{
        const res = normalizePayload({{ " USER_NAME ": " Alice " }});
        expect(res).toEqual({{ userName: "Alice" }});
    }});

    it('throws on null payload', () => {{
        expect(() => normalizePayload(null as any)).toThrow(TypeError);
    }});
}});
"""
        return {
            "task_id": task_id,
            "language": "typescript",
            "title": title,
            "instruction": instruction,
            "test_file": test_file,
            "test_code": test_code,
            "target_symbol": symbol.name,
            "target_file": symbol.file_path
        }
