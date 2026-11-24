# 🧪 AutoSWE: Testing Strategy & Verification Harness

## 1. Test Suite Structure
The test harness contains 30 comprehensive automated tests across 4 test modules:
- `tests/test_factory_pipeline.py`: End-to-end pipeline execution on e-commerce benchmarks.
- `tests/test_skills.py`: Core static security, Big-O profiling, architecture linting.
- `tests/test_advanced_skills.py`: Concurrency auditor, chaos fault injection, C4 generation.
- `tests/test_multi_repo.py`: Universal multi-repository verification across Data Pipelines, Auth Vaults, and Graph Services.
- `tests/test_resolver.py`: Local & remote repository ingestion, EnvironmentDetector, and standalone function mutations.

## 2. Running Verification
```bash
# Execute entire test harness
python -m pytest -v

# Run with coverage report
python -m pytest --cov=autoswe
```
All tests execute in under 15 seconds with 100% pass rate.
