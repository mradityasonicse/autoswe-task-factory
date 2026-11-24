import pytest
from pathlib import Path
from autoswe.polyglot import PolyglotEngine, PolyglotSymbol

def test_polyglot_detection(tmp_path):
    # Create fake ts and go files
    ts_file = tmp_path / "src" / "index.ts"
    ts_file.parent.mkdir(parents=True)
    ts_file.write_text("export function computeTax(amount: number): number { return amount * 0.1; }\n", encoding="utf-8")

    go_file = tmp_path / "main.go"
    go_file.write_text("package main\n\nfunc CalculateSum(a int, b int) int { return a + b }\n", encoding="utf-8")

    engine = PolyglotEngine(str(tmp_path))
    langs = engine.detect_languages()
    assert "typescript" in langs
    assert "go" in langs

    symbols = engine.scan_polyglot_symbols()
    sym_names = [s.name for s in symbols]
    assert "computeTax" in sym_names
    assert "CalculateSum" in sym_names

    # Test TS synthesis
    ts_sym = next(s for s in symbols if s.name == "computeTax")
    task_ts = engine.synthesize_ts_task(ts_sym)
    assert task_ts["language"] == "typescript"
    assert "normalizePayload" in task_ts["instruction"]
