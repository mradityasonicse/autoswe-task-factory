<div align="center">
  <img src="docs/architecture.svg" width="100%" alt="AutoSWE Task Factory &amp; Control Plane Architecture" />
  <h1>AutoSWE Task Factory &amp; Control Plane</h1>
  <p><strong>Synthesizing, curating, and benchmarking SWE-bench Verified &amp; Harbor v0.25.x coding tasks with 3-step mathematical validation proofs.</strong></p>

  <p>
    <a href="LICENSE"><img src="https://img.shields.io/badge/License-MIT-blue?style=for-the-badge" alt="License: MIT" /></a>
    <img src="https://img.shields.io/badge/Python-3.11%2B-3776AB?style=for-the-badge&logo=python&logoColor=white" alt="Python" />
    <img src="https://img.shields.io/badge/Pytest-51%2F51_Passing-10b981?style=for-the-badge&logo=pytest&logoColor=white" alt="Pytest 51/51" />
    <img src="https://img.shields.io/badge/FastAPI-Control_Plane-0ea5e9?style=for-the-badge&logo=fastapi&logoColor=white" alt="FastAPI" />
    <img src="https://img.shields.io/badge/Docker-Sandboxed-2496ED?style=for-the-badge&logo=docker&logoColor=white" alt="Docker" />
    <a href="https://github.com/mradityasonicse/autoswe-task-factory/stargazers"><img src="https://img.shields.io/github/stars/mradityasonicse/autoswe-task-factory?style=for-the-badge&color=2563eb" alt="GitHub Stars" /></a>
  </p>
</div>

---

## Overview

**AutoSWE** automates the end-to-end lifecycle of generating and verifying coding benchmark tasks from real repositories according to **SWE-bench Verified** and **Harbor v0.25.x** standards:

1. **Repository Pinning & Environment Inspection (`repo_resolver.py`, `env_detector.py`):** Resolves local directories, Git HTTPS/SSH repositories, or `.zip` archives into immutable content-addressed snapshots with SHA-256 tree digests, symlink/path-traversal guards, and static Python environment detection.
2. **AST & Hybrid Task Synthesis (`scanner.py`, `ast_mutator.py`, `bug_injector.py`, `llm_generator.py`):** Discovers candidate classes/functions via AST and synthesizes tasks across **4 structural archetypes** (`feature_addition`, `edge_case_bug_fix`, `data_validation`, `perf_optimization`) using deterministic AST mutation, fault/bug injection, or optional live LLM providers (Gemini, OpenAI, Anthropic).
3. **3-Step Verification Matrix (`verifier.py`, `sandbox.py`):** Executes every synthesized task across three disposable, secret-free sandboxes (Docker `--network=none --read-only` or isolated subprocess jail):
   - **Pre-Check:** Clean base repository passes baseline tests.
   - **Post-Check:** Reference patch + target tests pass together.
   - **Revert-Check:** Reference patch reverted + target tests **fail** (proving the tests are non-tautological).
4. **Control Plane API, Emberline Web Console & Durable Job Queue (`autoswe/api`, `autoswe/web`, `autoswe/jobs`, `autoswe/persistence`):** FastAPI REST API + SQLite WAL persistence + SHA-256 content-addressed artifact store + Emberline Web Console UI with immutable task versioning, reviewer approval gates, RBAC isolation (`eval_worker` cannot access reference patches), and audit ledger.
5. **Isolated Evaluation & Export (`autoswe/evaluation`, `packager.py`, `hf_exporter.py`, `harbor.py`):** Evaluates external candidate patches strictly against pinned snapshots + test suites without exposing reference solutions, and exports SWE-bench JSON, Hugging Face JSONL, and 17-file Harbor v0.25.x packages.

---

## 3-Step Verification Pipeline

```mermaid
flowchart LR
    Repo["Target Repo"] --> Pin["SHA-256 Snapshot &amp; AST Scan"]
    Pin --> Synth["AST Mutator / Bug Injector / LLM"]
    Synth --> Pre["1. Pre-Check: Base Tests PASS"]
    Pre --> Post["2. Post-Check: Patch + Target Tests PASS"]
    Post --> Rev["3. Revert-Check: Unpatched Target Tests FAIL"]
    Rev --> Export["Harbor v0.25.x / SWE-bench JSONL / Control Plane"]
```

---

## Quick Start

### 1. Installation

```bash
pip install -r requirements.txt
pip install -e .
```

### 2. Start the Production Control Plane & Web Console

```bash
python -m autoswe serve --host 127.0.0.1 --port 8000
```

- **Web Control Console:** `http://127.0.0.1:8000/`
- **OpenAPI / Swagger Docs:** `http://127.0.0.1:8000/docs`
- **Health & Readiness:** `http://127.0.0.1:8000/healthz` and `/readyz`
- **Prometheus Metrics:** `http://127.0.0.1:8000/metrics`

### 3. CLI Pipeline Commands

```bash
# Scan a repository for AST candidates
python -m autoswe scan --repo ./target_repos/mini_ecommerce

# Synthesize and 3-step verify 4 tasks
python -m autoswe run --repo ./target_repos/mini_ecommerce --count 4 --output ./output_tasks

# Run durable background job worker (decoupled queue mode)
python -m autoswe worker --once

# Run isolated candidate patch evaluation
python -m autoswe eval --task-version <task_version_id> --patch ./candidate.diff

# Export synthesized packages to Hugging Face SWE-bench JSONL
python -m autoswe export-hf --tasks ./output_tasks --dest ./output_tasks/swe_bench_dataset.jsonl

# Synthesize, 3-gate verify, and export 17-file Harbor v0.25.x packages + .zip
python -m autoswe harbor --repo ./target_repos/mini_ecommerce --count 2 --output ./output_tasks/harbor_packages

# Run the 20-point structural lint on any Harbor package
python -m autoswe lint --path ./output_tasks/harbor_packages/<package_name>

# Purge expired artifacts and staging dirs
python -m autoswe janitor
```

### 4. Docker Deployment

```bash
cp .env.example .env
# Edit .env with strong tokens and optional LLM API keys
docker compose up --build -d
```

---

## Security & RBAC

- **Strict Bearer Authentication:** Set `AUTOSWE_AUTH_REQUIRED=true` and configure `AUTOSWE_ADMIN_TOKEN`, `AUTOSWE_REVIEWER_TOKEN`, `AUTOSWE_MEMBER_TOKEN`, and `AUTOSWE_EVAL_TOKEN` in `.env` for production deployments.
- **Role Isolation:** `eval_worker` actors are blocked at both the service and artifact-store ACL layers from reading `REFERENCE_SOLUTION` blobs (`patch.diff`) or triggering curation/export endpoints.
- **Path & Sandbox Guards:** Unified diffs are validated against path-traversal, symlinks, `.git` writes, and absolute paths before `git apply`. Untrusted repository execution runs with a strict `SAFE_ENV_ALLOWLIST`.
- **Secret Redaction:** API keys, bearer tokens, and URL credentials are scrubbed before database persistence and structured JSON logging.

---

## Testing & Specifications

- Specifications: [ARCHITECTURE.md](ARCHITECTURE.md) · [DESIGN.md](DESIGN.md) · [SECURITY.md](SECURITY.md) · [TESTING.md](TESTING.md)
- Verified locally: **51 passed, 0 failed**

```bash
python -m pytest -q tests
```

---

## License

MIT © [Aditya Soni](https://github.com/mradityasonicse)
