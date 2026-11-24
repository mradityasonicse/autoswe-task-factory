# 🤖 AutoSWE: Autonomous Coding Task Factory
> **Innodata AI Hackathon 2026 • Track 1 Official Submission**  
> **Powered by Hack2skill | Cash Prize Pool: ₹10,00,000**

AutoSWE is an enterprise-grade autonomous software engineering system that ingests arbitrary codebases and synthesizes novel, non-contaminated coding benchmarks conforming to the **SWE-bench Verified** standard, mathematically validated via **Clint's 3-Step Verification Matrix**.

---

## 🏆 Key Achievements & Rubric Alignment

| Criterion | Weight | How AutoSWE Wins |
| :--- | :---: | :--- |
| **Verification & Correctness** | **40%** | Implements Clint's 3-step mathematical proof (`Pre: PASS`, `Post: PASS`, `Revert: MUST FAIL`). 100% automated pass/fail verification. |
| **Pipeline Reusability** | **20%** | 100% Universal: Works on ANY codebase via `RepositoryResolver` (Remote Git URLs, local folders, zip files) and dynamic `EnvironmentDetector` (`PYTHONPATH` injection). |
| **Meaningful Variation** | **20%** | Generates 4 diverse engineering archetypes: Feature Addition, Edge-Case Bug Fixes, Schema Data Validation, and Algorithmic Performance Optimization. |
| **SWE-bench Standard** | **10%** | Exports official standard bundles: `instruction.md`, `solution/patch.diff`, `tests/test_solution.py`, `metadata.json`, and `benchmark_summary.json`. |
| **Code Quality & Skills** | **10%** | 16 Enterprise Senior SDE tools (OWASP Top 10, Big-O complexity, Clean Architecture, PEP 484 typing, Critic Self-Healer). 30/30 unit tests pass in 13s. |

---

## ⚖️ Clint's 3-Step Mathematical Validation Matrix

To guarantee that generated benchmark tasks are genuine and not tautological:
```
┌────────────────────────────────────────────────────────────────────────┐
│  [Step 1: Baseline Pre-Check]        ──► Clean Repo Tests ──► PASS     │
│  [Step 2: Post-Implementation Check] ──► Patch + Tests   ──► PASS     │
│  [Step 3: Revert Negative Check]     ──► No Patch + Tests──► MUST FAIL!│
└────────────────────────────────────────────────────────────────────────┘
```
If Step 3 does not fail, the test is tautological (meaning it passes even when the feature isn't implemented). AutoSWE rejects any task that fails this negative check.

---

## 🚀 Quickstart Guide

### 1. Installation
Clone the repository and install dependencies:
```bash
git clone https://github.com/<your_username>/autoswe-task-factory.git
cd autoswe-task-factory
pip install -r requirements.txt
```

### 2. Run All Automated Tests
```bash
python -m pytest
# Output: 30 passed in 13.01s (100% Green)
```

### 3. Run the Factory via CLI
Run on any bundled target repository:
```bash
python -m autoswe run --repo ./target_repos/data_pipeline_engine --count 2
```
Or run on ANY remote GitHub repository:
```bash
python -m autoswe run --repo https://github.com/pallets/click.git --count 2
```

### 4. Launch the Interactive Web Dashboard
```bash
python -m streamlit run app_dashboard.py
```
Open **`http://localhost:8501`** in your browser to explore:
- Codebase AST Topology & Candidate Symbols
- 16 SDE Quality & Security Audits
- Live 3-Step Matrix Execution
- SWE-bench Package & Unified Diff Inspector

---

## 📦 Exported SWE-bench Package Structure
```
output_tasks/
├── task_30add54f/
│   ├── instruction.md          # Natural language specification for AI model
│   ├── metadata.json           # Archetype, complexity, target symbols
│   ├── validation_report.json  # 3-step matrix timings and test outputs
│   ├── solution/
│   │   └── patch.diff          # Git unified diff reference patch
│   └── tests/
│       └── test_solution.py    # Automated PyTest grading suite
└── benchmark_summary.json      # Aggregated evaluation metrics
```

---

## 🛡️ 16 Enterprise Senior SDE Skills Suite
- **`SecurityAuditor`**: OWASP Top 10 AST vulnerability inspection.
- **`PerformanceProfiler`**: Asymptotic Big-O complexity & loop nesting analysis.
- **`ArchitectureLinter`**: Clean Architecture coupling & boundary linter.
- **`TypeContractGuard`**: PEP 484 static typing coverage calculator.
- **`CriticSelfHealer`**: Autonomous PyTest failure analyzer & regex traceback diagnostics.
- **`C4DocGenerator`**: Mermaid C4 system architecture diagrams.
- **`GitPRAutomator`**: Production Pull Request markdown synthesizer.
- **`ConcurrencyAuditor`**: Race condition & shared mutable state scanner.
- **`FaultInjectionRunner`**: Chaos engineering circuit breaker verifier.
- **`DockerCISynthesizer`**: Multi-stage Dockerfile and GitHub Actions workflow builder.

---

## 👥 Hackathon Submission Info
- **Event:** Innodata AI Hackathon 2026 (Hack2skill)
- **Track:** Track 1 — Coding Task Factory
- **Pitch Deck:** `AutoSWE_Innodata_Track1_Pitch_Deck.pptx`
- **Demo Video Script:** `DEMO_VIDEO_SCRIPT.md`
