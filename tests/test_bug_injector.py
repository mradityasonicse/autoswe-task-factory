import pytest
from pathlib import Path
from autoswe.bug_injector import BugInjectionEngine, BugCategory
from autoswe.models import CodeSymbol

def test_bug_injection_boundary():
    repo_dir = Path("target_repos/mini_ecommerce").resolve()
    engine = BugInjectionEngine(str(repo_dir))
    
    symbol = CodeSymbol(
        name="ShoppingCart",
        symbol_type="class",
        file_path="app/cart.py",
        line_start=1,
        line_end=40,
        docstring="",
        complexity_score=2,
        code_snippet="class ShoppingCart:\n    pass\n"
    )

    req, sol = engine.inject_bug_task(symbol, category=BugCategory.BOUNDARY_CONDITION)
    assert req.task_id.startswith("bugfix_")
    assert "Boundary" in req.title
    assert "assert obj.calculate_tiered_rate" in sol.test_code
    assert "diff --git" in sol.patch_diff

def test_bug_injection_none_omission():
    repo_dir = Path("target_repos/mini_ecommerce").resolve()
    engine = BugInjectionEngine(str(repo_dir))
    
    symbol = CodeSymbol(
        name="PricingRule",
        symbol_type="class",
        file_path="app/pricing.py",
        line_start=1,
        line_end=20,
        docstring="",
        complexity_score=1,
        code_snippet="class PricingRule:\n    pass\n"
    )

    req, sol = engine.inject_bug_task(symbol, category=BugCategory.NONE_OMISSION)
    assert "NoneType" in req.title
    assert "assert result == {}" in sol.test_code
    assert sol.modified_content is not None

def test_bug_injection_off_by_one():
    repo_dir = Path("target_repos/mini_ecommerce").resolve()
    engine = BugInjectionEngine(str(repo_dir))
    
    symbol = CodeSymbol(
        name="InventoryManager",
        symbol_type="class",
        file_path="app/inventory.py",
        line_start=1,
        line_end=30,
        docstring="",
        complexity_score=2,
        code_snippet="class InventoryManager:\n    pass\n"
    )

    req, sol = engine.inject_bug_task(symbol, category=BugCategory.OFF_BY_ONE)
    assert "Off-By-One" in req.title
    assert "page_size" in sol.test_code
