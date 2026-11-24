import pytest
from autoswe.skills.spec_architect import SpecArchitect
from autoswe.skills.db_migration_advisor import DBMigrationAdvisor
from autoswe.skills.api_contract_verifier import APIContractVerifier
from autoswe.skills.test_harness_architect import TestHarnessArchitect
from autoswe.skills.concurrency_auditor import ConcurrencyAuditor
from autoswe.skills.refactor_engine import RefactorEngine
from autoswe.skills.c4_doc_generator import C4DocGenerator
from autoswe.skills.docker_ci_synthesizer import DockerCISynthesizer
from autoswe.skills.observability_tracer import ObservabilityTracer
from autoswe.skills.fault_injection_runner import FaultInjectionRunner

def test_spec_architect():
    story = SpecArchitect.generate_bdd_spec("Cart Voucher", ["Valid code gives 20% discount"])
    assert story.role == "System User / API Client"
    assert len(story.acceptance_scenarios) == 1
    assert "Given a valid system state" in story.acceptance_scenarios[0]

def test_db_migration_advisor():
    sql = """
    CREATE TABLE orders (
        order_id UUID PRIMARY KEY,
        user_id UUID,
        FOREIGN KEY (user_id) REFERENCES users(id)
    );
    """
    res = DBMigrationAdvisor.analyze_sql_schema(sql)
    assert res.has_primary_key is True
    assert "user_id" in res.missing_indexes
    assert len(res.recommendations) > 0

def test_api_contract_verifier():
    endpoints = [
        {"path": "/api/v1/checkout", "method": "POST", "status": 201, "has_validation": True},
        {"path": "/api/v1/update", "method": "POST", "status": 500, "has_validation": False}
    ]
    report = APIContractVerifier.audit_api_endpoints(endpoints)
    assert report.total_endpoints == 2
    assert report.compliant_endpoints == 1
    assert len(report.breaking_change_risks) >= 1

def test_test_harness_architect():
    strategy = TestHarnessArchitect.design_test_suite("Cart", ["add_item", "get_total"])
    assert len(strategy.happy_path_tests) == 2
    assert len(strategy.boundary_edge_cases) == 2
    assert "cart_instance" in strategy.suggested_fixtures

def test_concurrency_auditor():
    unsafe_code = """
COUNTER = 0
def increment():
    global COUNTER
    COUNTER += 1
"""
    findings = ConcurrencyAuditor.audit_concurrency(unsafe_code)
    assert len(findings) == 1
    assert findings[0].issue == "UNSYNCHRONIZED_GLOBAL_MUTATION"

def test_refactor_engine():
    long_code = "def large_method():\n" + ("    x = 1\n" * 40)
    smells = RefactorEngine.detect_code_smells(long_code)
    assert any(s.smell_type == "LONG_METHOD" for s in smells)

def test_c4_doc_generator():
    mermaid = C4DocGenerator.generate_c4_mermaid("ECommerce", [
        {"id": "WebUI", "name": "Frontend Web App", "desc": "React / Next.js"},
        {"id": "APIServer", "name": "Backend API", "desc": "FastAPI Service"}
    ])
    assert "flowchart TD" in mermaid
    assert "Frontend Web App" in mermaid

def test_docker_ci_synthesizer():
    dockerfile = DockerCISynthesizer.generate_dockerfile("3.11-slim")
    assert "FROM python:3.11-slim" in dockerfile
    assert "WORKDIR /app" in dockerfile
    
    ci_yaml = DockerCISynthesizer.generate_github_ci_yaml()
    assert "name: AutoSWE CI Verification" in ci_yaml

def test_observability_tracer():
    json_event = ObservabilityTracer.emit_structured_event("task_verified", {"task_id": "t123"})
    assert "task_verified" in json_event
    assert "OpenTelemetry-v1" in json_event

def test_fault_injection_runner():
    counter = {"calls": 0}
    def flappy_function():
        counter["calls"] += 1
        if counter["calls"] < 2:
            raise ConnectionError("Temporary timeout")
        return "SUCCESS"

    result = FaultInjectionRunner.execute_with_circuit_breaker(flappy_function, max_retries=3, backoff_sec=0.01)
    assert result == "SUCCESS"
    assert counter["calls"] == 2
