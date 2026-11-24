# 🏛️ AutoSWE: System Architecture Specification

## 1. System Overview
AutoSWE is an autonomous, compile-time benchmark synthesis factory designed to evaluate frontier AI models against non-contaminated codebase tasks.

## 2. C4 Architecture Model

### Level 1: Context Diagram
```mermaid
flowchart TD
    User["Innodata AI Evaluator / Engineer"] -->|Inputs Repo URL / Path| AutoSWE["AutoSWE Engine"]
    AutoSWE -->|Scans Codebase| TargetRepo["Target Python Repository"]
    AutoSWE -->|Executes Isolated Tests| PyTestHarness["Isolated PyTest Subprocess"]
    AutoSWE -->|Exports| TaskBundles["SWE-bench Task Bundles (instruction.md, patch.diff, tests)"]
```

### Level 2: Container Diagram
```mermaid
flowchart LR
    Resolver["RepositoryResolver"] --> Detector["EnvironmentDetector"]
    Detector --> Scanner["ASTScanner"]
    Scanner --> Mutator["UniversalASTMutator"]
    Mutator --> Patcher["CodePatcher"]
    Patcher --> Verifier["MatrixVerifier"]
    Verifier <--> Critic["CriticSelfHealer"]
    Verifier --> Packager["SWEPackager"]
```

## 3. Data Flow & Subprocess Isolation
- Subprocess executions strictly utilize `stdin=subprocess.DEVNULL` to prevent OS console deadlocks on Windows/Linux.
- File modifications occur in-place with isolated Git checkout rollback via `git checkout HEAD -- <file>` to maintain zero state drift.
- `EnvironmentDetector` injects discovered package paths into `PYTHONPATH` before test execution.
