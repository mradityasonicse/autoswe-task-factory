import pytest
from pathlib import Path
from autoswe.models import TaskArchetype
from autoswe.scanner import ASTScanner
from autoswe.generator import TaskSynthesizer
from autoswe.verifier import MatrixVerifier
from autoswe.packager import SWEPackager

@pytest.mark.parametrize("repo_rel", [
    "target_repos/data_pipeline_engine",
    "target_repos/secure_auth_vault",
    "target_repos/algorithmic_graph_service"
])
def test_multi_repo_task_synthesis_and_proof(repo_rel):
    base_dir = Path(__file__).parent.parent
    repo_dir = str(base_dir / repo_rel)

    scanner = ASTScanner(repo_dir)
    symbols = scanner.scan()
    assert len(symbols) > 0, f"No symbols discovered in {repo_rel}"

    # Pick a class symbol
    class_symbols = [s for s in symbols if s.symbol_type == "class"]
    assert len(class_symbols) > 0, f"No class symbols in {repo_rel}"
    target_symbol = class_symbols[0]

    synthesizer = TaskSynthesizer(repo_dir)
    verifier = MatrixVerifier(repo_dir)

    # Test Archetype A: Feature Addition
    req, sol = synthesizer.generate_task(target_symbol, TaskArchetype.FEATURE_ADDITION)
    assert req.task_id.startswith("task_")
    assert "set_tag" in sol.modified_content

    # Run Clint's 3-step proof
    report = verifier.verify_task(req, sol)
    assert report.pre_check.passed is True, f"Pre-check failed in {repo_rel}: {report.pre_check.stderr}"
    assert report.post_check.passed is True, f"Post-check failed in {repo_rel}: {report.post_check.stderr}"
    assert report.revert_check.passed is True, f"Revert-check expected failure did not occur in {repo_rel}"
    assert report.is_valid is True
    assert "VERIFIED" in report.verdict_summary

@pytest.mark.parametrize("archetype", [
    TaskArchetype.EDGE_CASE_BUG_FIX,
    TaskArchetype.DATA_VALIDATION,
    TaskArchetype.PERF_OPTIMIZATION
])
def test_ast_mutator_all_archetypes(archetype):
    base_dir = Path(__file__).parent.parent
    repo_dir = str(base_dir / "target_repos" / "data_pipeline_engine")

    scanner = ASTScanner(repo_dir)
    symbols = scanner.scan()
    class_symbols = [s for s in symbols if s.symbol_type == "class"]
    target_symbol = class_symbols[0]

    synthesizer = TaskSynthesizer(repo_dir)
    verifier = MatrixVerifier(repo_dir)

    req, sol = synthesizer.generate_task(target_symbol, archetype)
    report = verifier.verify_task(req, sol)

    assert report.pre_check.passed is True
    assert report.post_check.passed is True
    assert report.revert_check.passed is True
    assert report.is_valid is True
