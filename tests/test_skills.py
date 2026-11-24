import pytest
from autoswe.skills.security_auditor import SecurityAuditor
from autoswe.skills.perf_profiler import PerformanceProfiler
from autoswe.skills.architecture_linter import ArchitectureLinter
from autoswe.skills.type_contract_guard import TypeContractGuard
from autoswe.skills.git_pr_automator import GitPRAutomator
from autoswe.skills.critic_self_heal import CriticSelfHealer

def test_security_auditor_detects_eval():
    auditor = SecurityAuditor()
    unsafe_code = """
def run_user_input(payload):
    return eval(payload)
"""
    report = auditor.audit_code(unsafe_code)
    assert report.is_safe is False
    assert any(f.rule_id == "SEC-DANGEROUS-EXEC" for f in report.findings)

def test_security_auditor_clean_code():
    auditor = SecurityAuditor()
    clean_code = """
def add_numbers(a: int, b: int) -> int:
    return a + b
"""
    report = auditor.audit_code(clean_code)
    assert report.is_safe is True
    assert len(report.findings) == 0

def test_perf_profiler_nested_loops():
    profiler = PerformanceProfiler()
    nested_code = """
def slow_pair_match(arr1, arr2):
    matches = []
    for x in arr1:
        for y in arr2:
            if x == y:
                matches.append(x)
    return matches
"""
    report = profiler.profile_ast(nested_code)
    assert report.nested_loop_depth == 2
    assert "O(N^2)" in report.estimated_time_complexity

def test_architecture_linter():
    linter = ArchitectureLinter()
    bad_func = """
def overloaded_fn(a, b, c, d, e, f, g):
    pass
"""
    report = linter.check_architecture(bad_func)
    assert any(v.category == "TOO_MANY_PARAMETERS" for v in report.violations)

def test_type_contract_guard():
    guard = TypeContractGuard()
    typed_code = """
def calculate_area(width: float, height: float) -> float:
    return width * height
"""
    result = guard.inspect_typing(typed_code)
    assert result.type_coverage_percentage == 100.0
    assert len(result.missing_annotations) == 0

def test_git_pr_automator():
    meta = {
        "task_id": "task_demo_123",
        "title": "Add Discount Vouchers",
        "archetype": "feature_addition",
        "target_file": "app/cart.py",
        "acceptance_criteria": ["Support SAVE10", "Reject Invalid"]
    }
    val_report = {
        "pre_check": {"passed": True, "execution_time_sec": 0.2},
        "post_check": {"passed": True, "execution_time_sec": 0.3},
        "revert_check": {"passed": True, "execution_time_sec": 0.25}
    }
    pr_md = GitPRAutomator.generate_pr_markdown(meta, val_report)
    assert "task_demo_123" in pr_md
    assert "Clint's 3-Step Mathematical Validation Proof" in pr_md

def test_critic_diagnostics():
    stderr = "AttributeError: 'ShoppingCart' object has no attribute 'apply_voucher'"
    diagnosis = CriticSelfHealer.diagnose_failure(stderr, "")
    assert diagnosis["error_type"] == "ATTRIBUTE_ERROR"
    assert "Missing attribute or method" in diagnosis["suggested_fix"]
