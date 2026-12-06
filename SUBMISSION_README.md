# AutoSWE: Autonomous Coding Task Factory
> **Innodata Frontier AI Hackathon 2026 — Track 1 Official Submission**  
> **Harbor v0.25.x + SWE-bench Verified • Clint's 3-Step Matrix • 3-Gate Quality Control**

AutoSWE is an end-to-end coding task factory that ingests any Git repository, local folder, or `.zip` archive, synthesizes non-contaminated multi-step engineering tasks grounded in the real module AST, verifies them with real sandboxed execution and 3-gate quality checks, and exports Harbor v0.25.x (`schema_version = "1.4"`) and SWE-bench Verified packages.

---

## Key Capabilities & Rubric Alignment

| Criterion | Weight | AutoSWE Implementation |
| :--- | :---: | :--- |
| **Verification & Correctness** | **40%** | Clint's 3-Step Matrix (`Pre: PASS`, `Post: PASS`, `Revert: MUST FAIL`) + 3-Gate Quality Control (20-point Harbor structural lint + real oracle `0.0 -> 1.0` + `QualityJudge`). |
| **Pipeline Reusability** | **20%** | `RepositoryResolver` uses `git ls-remote` baseline pinning (zero REST API rate limits) + `<repo>-<commit12>` clone cache; `EnvironmentDetector` auto-profiles `python`/`typescript`/`cpp` and composes repo-aware regression commands. |
| **Meaningful Variation** | **20%** | Generates 4 structural engineering archetypes (`feature_addition`, `edge_case_bug_fix`, `data_validation`, `perf_optimization`) via AST mutation, bug injection, or optional hybrid LLMs. |
| **Harbor & SWE-bench Compliance** | **10%** | Exports both 17-file Harbor v0.25.x multi-step packages (`task.toml` schema `1.4`, `environment/Dockerfile`, `tests/helpers.sh`, `steps/step-1..3/`) and SWE-bench / Hugging Face JSONL bundles. |
| **Engineering Quality & Security** | **10%** | FastAPI Control Plane + SQLite WAL + SHA-256 artifact store with `eval_worker` ACL isolation, secret redaction, path-traversal guards, multi-step `min_reward` trials, and **51/51** passing PyTest suites. |

---

## 3-Gate Quality Control & 3-Step Matrix

1. **Gate 1 — 20-Point Harbor Structural Lint (`autoswe/harbor.py`):** Validates root files (3), manifest schema `1.4` & `[[steps]]` wiring (3), Dockerfile `FROM` & pinned `baseline_commit` (2), and per-step completeness across `step-1..3` (12).
2. **Gate 2 — Real Oracle Evidence (`autoswe/verifier.py`):** Runs baseline tests (`PASS`), patched feature + regression tests (`PASS`, reward `1.0`), and unpatched feature tests (`FAIL`, reward `0.0`) inside isolated workspaces.
3. **Gate 3 — Quality Judge (`autoswe/quality_gates.py`):** Scores `requirements_clarity`, `test_discrimination`, and `regression_protection` with optional LLM evaluation.

---

## Quickstart Commands

```bash
# Run all 51 automated tests (unit, API, security, Harbor compliance)
python -m pytest -v

# Generate & 3-gate verify 17-file Harbor v0.25.x packages + .zip archives
python -m autoswe harbor --repo ./target_repos/mini_ecommerce --count 2 --output ./output_tasks/harbor_packages

# Run the 20-point structural lint on any Harbor package
python -m autoswe lint --path ./output_tasks/harbor_packages/<package_name>

# Run standard SWE-bench task synthesis
python -m autoswe run --repo ./target_repos/data_pipeline_engine --count 2

# Start FastAPI Control Plane & API (/docs, /api/v1/trials, /api/v1/leaderboard)
python -m autoswe serve --host 127.0.0.1 --port 8000
```
