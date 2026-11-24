import pytest
from pathlib import Path
from autoswe.multi_file_mutator import MultiFileASTMutator
from autoswe.models import CodeSymbol

def test_multi_file_synthesis():
    repo_dir = Path("target_repos/mini_ecommerce").resolve()
    mutator = MultiFileASTMutator(str(repo_dir))

    assert mutator.can_synthesize_multi_file() is True

    sym_a = CodeSymbol(
        name="PricingRule",
        symbol_type="class",
        file_path="app/pricing.py",
        line_start=1,
        line_end=20,
        docstring="",
        complexity_score=1,
        code_snippet="class PricingRule:\n    pass\n"
    )
    sym_b = CodeSymbol(
        name="ShoppingCart",
        symbol_type="class",
        file_path="app/cart.py",
        line_start=1,
        line_end=40,
        docstring="",
        complexity_score=2,
        code_snippet="class ShoppingCart:\n    pass\n"
    )

    req, sol = mutator.synthesize_cross_module_task("app/pricing.py", sym_a, "app/cart.py", sym_b)
    assert req.task_id.startswith("multifile_")
    assert "Cross-Module" in req.title
    assert "app/pricing.py" in req.target_file
    assert "app/cart.py" in req.target_file
    assert "inspect_shoppingcart_contract" in sol.test_code
