import pytest
import shutil
from pathlib import Path
from autoswe.models import TaskArchetype
from autoswe.scanner import ASTScanner
from autoswe.generator import TaskSynthesizer
from autoswe.verifier import MatrixVerifier
from autoswe.packager import SWEPackager

@pytest.fixture
def repo_path():
    return str(Path(__file__).parent.parent / "target_repos" / "mini_ecommerce")

@pytest.fixture
def temp_output(tmp_path):
    return str(tmp_path / "test_output")

def test_ast_scanner(repo_path):
    scanner = ASTScanner(repo_path)
    symbols = scanner.scan()
    assert len(symbols) >= 10
    names = [s.name for s in symbols]
    assert "ShoppingCart" in names
    assert "InventoryManager" in names
    assert "PricingEngine" in names

def test_task_synthesis(repo_path):
    scanner = ASTScanner(repo_path)
    symbols = scanner.scan()
    synthesizer = TaskSynthesizer(repo_path)
    
    req, sol = synthesizer.generate_task(symbols[0], TaskArchetype.FEATURE_ADDITION)
    assert req.task_id.startswith("task_")
    assert "apply_voucher" in sol.modified_content
    assert "def test_" in sol.test_code
    assert sol.test_file_path.endswith(".py")

def test_clint_three_step_verification(repo_path):
    scanner = ASTScanner(repo_path)
    symbols = scanner.scan()
    synthesizer = TaskSynthesizer(repo_path)
    verifier = MatrixVerifier(repo_path)
    
    req, sol = synthesizer.generate_task(symbols[0], TaskArchetype.FEATURE_ADDITION)
    report = verifier.verify_task(req, sol)
    
    # Assert Clint's 3-step proof
    assert report.pre_check.passed is True
    assert report.post_check.passed is True
    assert report.revert_check.passed is True  # Expected failure confirmed
    assert report.is_valid is True
    assert "VERIFIED" in report.verdict_summary

def test_swe_packaging(repo_path, temp_output):
    scanner = ASTScanner(repo_path)
    symbols = scanner.scan()
    synthesizer = TaskSynthesizer(repo_path)
    verifier = MatrixVerifier(repo_path)
    packager = SWEPackager(temp_output)
    
    req, sol = synthesizer.generate_task(symbols[0], TaskArchetype.PERF_OPTIMIZATION)
    report = verifier.verify_task(req, sol)
    
    pkg_dir = packager.export_package(req, sol, report, repo_name="mini_ecommerce")
    assert pkg_dir.exists()
    assert (pkg_dir / "instruction.md").exists()
    assert (pkg_dir / "metadata.json").exists()
    assert (pkg_dir / "validation_report.json").exists()
    assert (pkg_dir / "solution" / "patch.diff").exists()
    assert (pkg_dir / "tests" / "test_solution.py").exists()
