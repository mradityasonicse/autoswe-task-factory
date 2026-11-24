import pytest
from pathlib import Path
from autoswe.repo_resolver import RepositoryResolver
from autoswe.env_detector import EnvironmentDetector
from autoswe.scanner import ASTScanner
from autoswe.generator import TaskSynthesizer
from autoswe.verifier import MatrixVerifier
from autoswe.models import TaskArchetype

def test_repository_resolver_local():
    resolver = RepositoryResolver()
    base_dir = Path(__file__).parent.parent
    local_target = base_dir / "target_repos" / "data_pipeline_engine"
    
    repo_path, repo_name = resolver.resolve(str(local_target))
    assert repo_path.exists()
    assert repo_name == "data_pipeline_engine"

def test_environment_detector():
    base_dir = Path(__file__).parent.parent
    local_target = base_dir / "target_repos" / "algorithmic_graph_service"
    
    detector = EnvironmentDetector(str(local_target))
    meta = detector.inspect()
    assert meta["repo_name"] == "algorithmic_graph_service"
    assert "pythonpath_env" in meta
    assert len(meta["source_roots"]) >= 1

def test_universal_mutator_standalone_function():
    base_dir = Path(__file__).parent.parent
    local_target = base_dir / "target_repos" / "data_pipeline_engine"
    
    scanner = ASTScanner(str(local_target))
    symbols = scanner.scan()
    # Find any function symbol
    funcs = [s for s in symbols if s.symbol_type == "function"]
    if funcs:
        func_symbol = funcs[0]
        synthesizer = TaskSynthesizer(str(local_target))
        verifier = MatrixVerifier(str(local_target))
        
        req, sol = synthesizer.generate_task(func_symbol, TaskArchetype.FEATURE_ADDITION)
        assert f"{func_symbol.name}_with_metadata" in sol.modified_content
        
        report = verifier.verify_task(req, sol)
        assert report.pre_check.passed is True
        assert report.post_check.passed is True
        assert report.revert_check.passed is True
        assert report.is_valid is True
