import pytest
from pathlib import Path
from autoswe.llm_generator import GeminiTaskSynthesizer
from autoswe.generator import TaskSynthesizer
from autoswe.scanner import ASTScanner
from autoswe.models import TaskArchetype

def test_gemini_synthesizer_fallback_without_key():
    repo_dir = Path("target_repos/mini_ecommerce").resolve()
    scanner = ASTScanner(str(repo_dir))
    symbols = scanner.scan()
    assert len(symbols) > 0

    sym = [s for s in symbols if s.symbol_type == "class"][0]

    # Synthesizer with empty key should cleanly fallback to UniversalASTMutator
    synth = GeminiTaskSynthesizer(str(repo_dir), api_key="")
    assert not synth.is_api_available()

    req, sol, report, telemetry = synth.synthesize_task(sym, TaskArchetype.FEATURE_ADDITION)
    assert req.task_id.startswith("task_")
    assert report.is_valid is True
    assert telemetry["fallback_used"] is True
    assert "UniversalAST" in telemetry["engine"]

def test_generator_llm_task_integration():
    repo_dir = Path("target_repos/mini_ecommerce").resolve()
    scanner = ASTScanner(str(repo_dir))
    symbols = scanner.scan()
    sym = [s for s in symbols if s.symbol_type == "class"][0]

    gen = TaskSynthesizer(str(repo_dir), api_key="")
    req, sol, report, telemetry = gen.generate_llm_task(sym, TaskArchetype.EDGE_CASE_BUG_FIX)
    assert report.is_valid is True
    assert report.pre_check.passed is True
    assert report.post_check.passed is True
    assert report.revert_check.passed is True
