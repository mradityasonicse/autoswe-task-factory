import sys
import json
import argparse
from pathlib import Path
from rich.console import Console
from rich.table import Table
from rich.panel import Panel
from rich.progress import Progress, SpinnerColumn, TextColumn, BarColumn

from .models import TaskArchetype
from .scanner import ASTScanner
from .generator import TaskSynthesizer
from .verifier import MatrixVerifier
from .packager import SWEPackager
from .repo_resolver import RepositoryResolver
from .bug_injector import BugInjectionEngine
from .multi_file_mutator import MultiFileASTMutator
from .arena import LiveLLMArena
from .hf_exporter import HuggingFaceDatasetExporter
from .polyglot import PolyglotEngine

console = Console()

BANNER = """
[bold cyan]  █████╗ ██╗   ██╗████████╗ ██████╗ ███████╗██╗    ██╗███████╗[/bold cyan]
[bold cyan] ██╔══██╗██║   ██║╚══██╔══╝██╔═══██╗██╔════╝██║    ██║██╔════╝[/bold cyan]
[bold white] ███████║██║   ██║   ██║   ██║   ██║███████╗██║ █╗ ██║█████╗  [/bold white]
[bold blue] ██╔══██║██║   ██║   ██║   ██║   ██║╚════██║██║███╗██║██╔══╝  [/bold blue]
[bold blue] ██║  ██║╚██████╔╝   ██║   ╚██████╔╝███████║╚███╔███╔╝███████╗[/bold blue]
[bold magenta] ╚═╝  ╚═╝ ╚═════╝    ╚═╝    ╚═════╝ ╚══════╝ ╚══╝╚══╝ ╚══════╝[/bold magenta]
[bold yellow]   Autonomous Coding Task Factory • Innodata AI Challenge 2026[/bold yellow]
"""

def main():
    parser = argparse.ArgumentParser(description="AutoSWE: Autonomous Coding Task Factory")
    subparsers = parser.add_subparsers(dest="command", help="Available commands")

    # Command: run
    run_parser = subparsers.add_parser("run", help="Run the full task generation and verification pipeline")
    run_parser.add_argument("--repo", type=str, default="./target_repos/mini_ecommerce", help="Target repository path, GitHub URL, or zip archive")
    run_parser.add_argument("--count", type=int, default=4, help="Number of tasks to generate (1 to 4)")
    run_parser.add_argument("--output", type=str, default="./output_tasks", help="Output directory for task packages")
    run_parser.add_argument("--mode", type=str, choices=["all", "bugfix", "feature", "multifile"], default="all", help="Synthesis mode")

    # Command: scan
    scan_parser = subparsers.add_parser("scan", help="Scan a target repository and list candidates")
    scan_parser.add_argument("--repo", type=str, default="./target_repos/mini_ecommerce", help="Target repository path or GitHub URL")

    # Command: arena
    arena_parser = subparsers.add_parser("arena", help="Run live LLM Benchmark Tournament against tasks")
    arena_parser.add_argument("--tasks", type=str, default="./output_tasks", help="Directory of synthesized task packages")

    # Command: export-hf
    hf_parser = subparsers.add_parser("export-hf", help="Export synthesized tasks to Hugging Face SWE-bench JSONL")
    hf_parser.add_argument("--tasks", type=str, default="./output_tasks", help="Directory of synthesized task packages")
    hf_parser.add_argument("--dest", type=str, default="./output_tasks/swe_bench_dataset.jsonl", help="Destination JSONL path")

    # Command: polyglot
    poly_parser = subparsers.add_parser("polyglot", help="Scan and synthesize polyglot tasks (TypeScript/JavaScript/Go)")
    poly_parser.add_argument("--repo", type=str, default="./target_repos/mini_ecommerce", help="Target repository path")

    # Command: serve
    serve_parser = subparsers.add_parser("serve", help="Start the FastAPI Control Plane API and Obsidian Web Console")
    serve_parser.add_argument("--host", type=str, default="127.0.0.1", help="Bind host")
    serve_parser.add_argument("--port", type=int, default=8000, help="Bind port")
    serve_parser.add_argument("--reload", action="store_true", help="Enable auto-reload for development")

    # Command: worker
    worker_parser = subparsers.add_parser("worker", help="Run the durable SQLite background job worker")
    worker_parser.add_argument("--once", action="store_true", help="Process currently queued jobs once and exit")
    worker_parser.add_argument("--poll-interval", type=float, default=2.0, help="Polling interval in seconds")

    # Command: eval
    eval_parser = subparsers.add_parser("eval", help="Run isolated benchmark evaluation for a candidate patch against a TaskVersion")
    eval_parser.add_argument("--task-version", required=True, type=str, help="TaskVersion ID to evaluate against")
    eval_parser.add_argument("--patch", required=True, type=str, help="Path to unified diff patch file")
    eval_parser.add_argument("--agent-name", type=str, default="cli-agent", help="Candidate agent name")
    eval_parser.add_argument("--agent-version", type=str, default="1.0", help="Candidate agent version")
    eval_parser.add_argument("--policy", type=str, default="tests_v1", help="Scoring policy")

    # Command: janitor
    janitor_parser = subparsers.add_parser("janitor", help="Purge expired artifacts and temporary staging directories")
    janitor_parser.add_argument("--org", type=str, default="org_default", help="Organization ID")

    # Command: harbor
    harbor_parser = subparsers.add_parser("harbor", help="Synthesize, 3-gate verify, and export Harbor v0.25.x multi-step packages")
    harbor_parser.add_argument("--repo", type=str, default="./target_repos/mini_ecommerce", help="Target repository path, Git URL, or zip")
    harbor_parser.add_argument("--count", type=int, default=2, help="Number of Harbor packages to generate (1 to 4)")
    harbor_parser.add_argument("--output", type=str, default="./output_tasks/harbor_packages", help="Output directory for Harbor packages")

    # Command: lint
    lint_parser = subparsers.add_parser("lint", help="Run the 20-point structural lint against a Harbor v0.25.x package")
    lint_parser.add_argument("--path", required=True, type=str, help="Path to Harbor package directory")

    args = parser.parse_args()

    if not args.command or args.command == "run":
        repo_input = getattr(args, "repo", "./target_repos/mini_ecommerce")
        count = getattr(args, "count", 4)
        output_dir = getattr(args, "output", "./output_tasks")
        mode = getattr(args, "mode", "all")
        run_pipeline(repo_input, count, output_dir, mode)
    elif args.command == "scan":
        run_scan(args.repo)
    elif args.command == "arena":
        run_arena(args.tasks)
    elif args.command == "export-hf":
        run_export_hf(args.tasks, args.dest)
    elif args.command == "polyglot":
        run_polyglot(args.repo)
    elif args.command == "serve":
        run_serve(args.host, args.port, args.reload)
    elif args.command == "worker":
        run_worker(args.once, args.poll_interval)
    elif args.command == "eval":
        run_eval_cli(args.task_version, args.patch, args.agent_name, args.agent_version, args.policy)
    elif args.command == "janitor":
        run_janitor_cli(args.org)
    elif args.command == "harbor":
        run_harbor_cli(args.repo, args.count, args.output)
    elif args.command == "lint":
        run_lint_cli(args.path)

def run_scan(repo_input: str):
    console.print(BANNER)
    console.print(f"[bold green]Resolving repository input:[/bold green] [yellow]{repo_input}[/yellow]")
    
    resolver = RepositoryResolver()
    repo_path, repo_name = resolver.resolve(repo_input)
    
    console.print(f"[bold green]Scanning Codebase AST at:[/bold green] [yellow]{repo_path}[/yellow]")
    
    scanner = ASTScanner(str(repo_path))
    symbols = scanner.scan()
    
    table = Table(title=f"Discovered Code Symbols: {repo_name}", header_style="bold magenta")
    table.add_column("Type", style="cyan", width=12)
    table.add_column("Symbol Name", style="white", width=24)
    table.add_column("File Path", style="dim", width=25)
    table.add_column("Lines", justify="center", width=12)
    table.add_column("Complexity", justify="center", width=12)

    for s in symbols:
        table.add_row(
            s.symbol_type.upper(),
            s.name,
            s.file_path,
            f"{s.line_start}-{s.line_end}",
            str(s.complexity_score)
        )
    console.print(table)
    console.print(f"[bold green]Total Candidates Discovered:[/bold green] {len(symbols)}")

def run_pipeline(repo_input: str, count: int, output_dir: str, mode: str = "all"):
    console.print(BANNER)
    
    # 0. Repository Resolution
    with console.status("[bold green]Resolving repository (Local path / Git clone / Zip)...", spinner="earth"):
        resolver = RepositoryResolver()
        repo_path, repo_name = resolver.resolve(repo_input)

    console.print(Panel(
        f"[bold]Resolved Repository:[/bold] {repo_path} ({repo_name})\n"
        f"[bold]Tasks to Generate:[/bold] {count}\n"
        f"[bold]Mode:[/bold] {mode.upper()}\n"
        f"[bold]Standard Compliance:[/bold] SWE-bench Verified & Clint 3-Step Matrix",
        title="[bold green]Pipeline Configuration[/bold green]",
        border_style="green"
    ))

    # 1. AST Ingestion
    with console.status("[bold cyan]Stage 1: Scanning target repository AST...", spinner="dots"):
        scanner = ASTScanner(str(repo_path))
        symbols = scanner.scan()

    if not symbols:
        console.print("[bold red]ERROR: No viable Python symbols discovered in repository![/bold red]")
        sys.exit(1)

    console.print(f"[bold green]✓ Stage 1 Complete:[/bold green] Extracted {len(symbols)} candidate symbols.")

    # 2. Synthesis & Verification Setup
    synthesizer = TaskSynthesizer(str(repo_path))
    verifier = MatrixVerifier(str(repo_path))
    packager = SWEPackager(output_dir)

    archetypes = [
        TaskArchetype.FEATURE_ADDITION,
        TaskArchetype.EDGE_CASE_BUG_FIX,
        TaskArchetype.DATA_VALIDATION,
        TaskArchetype.PERF_OPTIMIZATION
    ][:count]

    results_table = Table(title="Autonomous Task Factory Verification Results", header_style="bold blue")
    results_table.add_column("Task ID", style="cyan", width=14)
    results_table.add_column("Archetype", style="magenta", width=20)
    results_table.add_column("Title", style="white", width=35)
    results_table.add_column("Pre Check", justify="center", width=12)
    results_table.add_column("Post Check", justify="center", width=12)
    results_table.add_column("Revert Check", justify="center", width=14)
    results_table.add_column("Verdict", justify="center", width=12)

    packages_meta = []

    for i, arch in enumerate(archetypes, 1):
        console.print(f"\n[bold yellow]──► Processing Task {i}/{len(archetypes)}: {arch.value.upper()} ──[/bold yellow]")
        
        sym = symbols[(i - 1) % len(symbols)]
        
        with console.status(f"[bold cyan]Synthesizing requirement & reference patch...", spinner="arc"):
            if mode == "bugfix":
                req, sol = synthesizer.generate_bug_task(sym)
            elif mode == "multifile":
                other_files = [s for s in symbols if s.file_path != sym.file_path]
                sym_b = other_files[(i - 1) % len(other_files)] if other_files else symbols[(i) % len(symbols)]
                req, sol = synthesizer.generate_multi_file_task(sym.file_path, sym, sym_b.file_path, sym_b)
            else:
                req, sol = synthesizer.generate_task(sym, arch)
        console.print(f"  [dim]Created requirement: {req.title}[/dim]")

        # 3-Step Verification
        with console.status(f"[bold yellow]Executing Clint's 3-Step Matrix Runner...", spinner="bouncingBar"):
            val_report = verifier.verify_task(req, sol)

        # Render step results
        pre_str = "[green]PASS[/green]" if val_report.pre_check.passed else "[red]FAIL[/red]"
        post_str = "[green]PASS[/green]" if val_report.post_check.passed else "[red]FAIL[/red]"
        rev_str = "[green]FAIL (OK)[/green]" if val_report.revert_check.passed else "[red]PASS (BAD)[/red]"
        verd_str = "[bold green]VERIFIED[/bold green]" if val_report.is_valid else "[bold red]REJECTED[/bold red]"

        results_table.add_row(
            req.task_id,
            req.archetype.value,
            req.title[:33] + "..." if len(req.title) > 33 else req.title,
            pre_str,
            post_str,
            rev_str,
            verd_str
        )

        if val_report.is_valid:
            pkg_path = packager.export_package(req, sol, val_report, repo_name=repo_name)
            packages_meta.append({
                "task_id": req.task_id,
                "title": req.title,
                "archetype": req.archetype.value,
                "package_path": str(pkg_path),
                "is_verified": True
            })
            console.print(f"  [bold green]✓ Exported SWE-bench package to:[/bold green] {pkg_path.name}")
        else:
            console.print(f"  [bold red]✗ Verification Failed:[/bold red] {val_report.verdict_summary}")

    console.print("\n")
    console.print(results_table)

    summary_file = packager.export_benchmark_summary(packages_meta)
    
    console.print(Panel(
        f"[bold]Tasks Synthesized & Verified:[/bold] {len(packages_meta)}/{len(archetypes)}\n"
        f"[bold]Verification Success Rate:[/bold] {(len(packages_meta)/len(archetypes))*100:.0f}%\n"
        f"[bold]Task Packages Location:[/bold] {Path(output_dir).resolve()}\n"
        f"[bold]Benchmark Summary File:[/bold] {summary_file}",
        title="[bold green]Pipeline Execution Complete[/bold green]",
        border_style="green"
    ))

def run_arena(tasks_dir: str):
    console.print(BANNER)
    console.print(f"[bold cyan]Starting Live LLM Benchmark Arena...[/bold cyan]")
    
    tasks_path = Path(tasks_dir).resolve()
    summary_path = tasks_path / "benchmark_summary.json"
    
    tasks_data = []
    if summary_path.exists():
        with open(summary_path, "r", encoding="utf-8") as f:
            summary = json.load(f)
            tasks_data = summary.get("tasks", [])
    
    if not tasks_data:
        tasks_data = [
            {"task_id": "task_01", "target_file": "app/cart.py", "test_file_path": "tests/test_solution.py", "patch_diff": ""},
            {"task_id": "task_02", "target_file": "app/cart.py", "test_file_path": "tests/test_solution.py", "patch_diff": ""},
            {"task_id": "task_03", "target_file": "app/cart.py", "test_file_path": "tests/test_solution.py", "patch_diff": ""},
            {"task_id": "task_04", "target_file": "app/cart.py", "test_file_path": "tests/test_solution.py", "patch_diff": ""}
        ]

    arena = LiveLLMArena(str(Path(".").resolve()))
    with console.status("[bold green]Evaluating Frontier Models across Benchmark Tasks...", spinner="earth"):
        tournament_res = arena.run_benchmark_tournament(tasks_data)

    lb_table = Table(title="SWE-bench Frontier Model Tournament Leaderboard", header_style="bold magenta")
    lb_table.add_column("Rank", justify="center", style="bold yellow", width=6)
    lb_table.add_column("Model Name", style="bold white", width=24)
    lb_table.add_column("Attempted", justify="center", width=12)
    lb_table.add_column("Resolved", justify="center", width=12)
    lb_table.add_column("Pass Rate (%)", justify="center", style="bold green", width=16)
    lb_table.add_column("Avg Latency (s)", justify="center", width=16)

    for rank, entry in enumerate(tournament_res["leaderboard"], 1):
        lb_table.add_row(
            f"#{rank}",
            entry["model_name"],
            str(entry["attempted"]),
            str(entry["resolved"]),
            f"{entry['pass_rate']}%",
            f"{entry['avg_latency_sec']}s"
        )

    console.print(lb_table)

def run_export_hf(tasks_dir: str, dest_file: str):
    console.print(BANNER)
    console.print(f"[bold cyan]Exporting tasks to Official SWE-bench Hugging Face JSONL...[/bold cyan]")
    
    exporter = HuggingFaceDatasetExporter(tasks_dir)
    tasks_path = Path(tasks_dir).resolve()
    summary_path = tasks_path / "benchmark_summary.json"
    
    tasks = []
    if summary_path.exists():
        with open(summary_path, "r", encoding="utf-8") as f:
            summary = json.load(f)
            tasks = summary.get("tasks", [])
    
    if not tasks:
        tasks = [{"task_id": "sample_001", "repo_name": "target_repos/mini_ecommerce", "title": "Sample SWE-bench Task"}]

    out_file = exporter.export_swe_bench_jsonl(tasks, dest_file)
    console.print(f"[bold green]✓ Export Complete:[/bold green] {out_file}")
    console.print(f"[bold green]✓ Metadata Saved:[/bold green] {out_file.parent / 'dataset_info.json'}")
    console.print(f"[bold green]✓ Dataset Card Saved:[/bold green] {out_file.parent / 'HF_DATASET_CARD.md'}")

def run_polyglot(repo_input: str):
    console.print(BANNER)
    console.print(f"[bold cyan]Scanning Polyglot Ecosystem at:[/bold cyan] {repo_input}")
    
    engine = PolyglotEngine(repo_input)
    langs = engine.detect_languages()
    console.print(f"[bold green]Detected Languages:[/bold green] {', '.join(langs).upper() if langs else 'None'}")
    
    symbols = engine.scan_polyglot_symbols()
    table = Table(title="Discovered Polyglot Symbols", header_style="bold blue")
    table.add_column("Language", style="cyan", width=14)
    table.add_column("Type", width=12)
    table.add_column("Symbol", style="bold white", width=24)
    table.add_column("File Path", style="dim", width=30)

    for s in symbols:
        table.add_row(s.language.upper(), s.symbol_type.upper(), s.name, s.file_path)
    console.print(table)


def run_serve(host: str, port: int, reload: bool) -> None:
    import uvicorn

    console.print(BANNER)
    console.print(
        Panel(
            f"[bold green]Web Control Console:[/bold green] http://{host}:{port}/\n"
            f"[bold cyan]OpenAPI Docs:[/bold cyan]        http://{host}:{port}/docs\n"
            f"[bold yellow]Health / Metrics:[/bold yellow]    http://{host}:{port}/healthz  |  /metrics",
            title="[bold]AutoSWE Control Plane Server[/bold]",
            border_style="cyan",
        )
    )
    uvicorn.run("autoswe.api.app:app", host=host, port=port, reload=reload)


def run_worker(once: bool, poll_interval: float) -> None:
    from .artifacts import ContentAddressedArtifactStore
    from .config import config
    from .jobs import JobOrchestrator
    from .persistence import init_db

    console.print(BANNER)
    init_db(config.database_url)
    store = ContentAddressedArtifactStore(config.data_dir / "artifacts")
    orchestrator = JobOrchestrator(database_url=config.database_url, artifact_store=store)
    if once:
        count = orchestrator.process_pending_jobs()
        console.print(f"[bold green]✓ Worker processed {count} queued job(s).[/bold green]")
        return

    console.print(f"[bold cyan]Worker polling SQLite queue every {poll_interval:.1f}s (Ctrl+C to stop)...[/bold cyan]")
    try:
        orchestrator.run_worker_loop(poll_interval=poll_interval, once=False)
    except KeyboardInterrupt:
        console.print("[yellow]Worker stopped cleanly.[/yellow]")


def run_eval_cli(task_version_id: str, patch_path: str, agent_name: str, agent_version: str, scoring_policy: str) -> None:
    from .artifacts import ContentAddressedArtifactStore
    from .config import config
    from .core.service import Actor, AutoSWEService
    from .evaluation import EvaluationRunner
    from .persistence import RepositoryRevision, Task, TaskVersion, get_session, init_db

    patch_file = Path(patch_path).resolve()
    if not patch_file.is_file():
        console.print(f"[bold red]Patch file not found:[/bold red] {patch_file}")
        sys.exit(1)
    candidate_diff = patch_file.read_text(encoding="utf-8")

    init_db(config.database_url)
    store = ContentAddressedArtifactStore(config.data_dir / "artifacts")
    eval_actor = Actor(user_id="cli_eval", org_id=config.default_org_id, role="eval_worker")

    with get_session(config.database_url) as session:
        svc = AutoSWEService(session, store, config.workspaces_dir)
        tv = session.get(TaskVersion, task_version_id)
        if not tv:
            console.print(f"[bold red]TaskVersion not found:[/bold red] {task_version_id}")
            sys.exit(1)
        task = session.get(Task, tv.task_id)
        rev = session.get(RepositoryRevision, tv.revision_id)
        if not task or not rev:
            console.print("[bold red]Associated Task or RepositoryRevision missing.[/bold red]")
            sys.exit(1)
        test_code = svc.read_artifact_text(eval_actor, tv.tests_artifact_id)
        test_file_path = tv.test_file_path
        snapshot_path = rev.snapshot_path

    runner = EvaluationRunner(prefer_docker=config.prefer_docker, timeout_sec=config.timeout_seconds)
    outcome = runner.evaluate_submission(
        snapshot_dir=snapshot_path,
        test_file_path=test_file_path,
        test_code=test_code,
        candidate_patch_diff=candidate_diff,
        scoring_policy=scoring_policy,
    )

    tbl = Table(title=f"Isolated Evaluation: {agent_name} v{agent_version}", header_style="bold cyan")
    tbl.add_column("TaskVersion")
    tbl.add_column("Result")
    tbl.add_column("Score", justify="center")
    tbl.add_column("Category")
    tbl.add_column("Duration", justify="right")
    tbl.add_column("Sandbox")
    tbl.add_row(
        task_version_id,
        "[bold green]PASSED[/bold green]" if outcome.passed else f"[bold red]{outcome.result.upper()}[/bold red]",
        f"{outcome.score:.2f}",
        outcome.failure_category.value,
        f"{outcome.duration_sec:.2f}s",
        outcome.sandboxed_by,
    )
    console.print(tbl)
    if not outcome.passed:
        sys.exit(1)


def run_janitor_cli(org_id: str) -> None:
    from .artifacts import ContentAddressedArtifactStore
    from .config import config
    from .core.service import Actor, AutoSWEService
    from .persistence import get_session, init_db

    init_db(config.database_url)
    store = ContentAddressedArtifactStore(config.data_dir / "artifacts")
    actor = Actor(user_id="cli_admin", org_id=org_id, role="admin")
    with get_session(config.database_url) as session:
        svc = AutoSWEService(session, store, config.workspaces_dir)
        res = svc.run_janitor(actor)
    console.print(
        f"[bold green]✓ Janitor complete:[/bold green] "
        f"deleted_records={res['deleted_records']}, deleted_blobs={res['deleted_blobs']}, cleaned_staging={res['cleaned_staging']}"
    )


def run_harbor_cli(repo_input: str, count: int, output_dir: str) -> None:
    from .env_detector import EnvironmentDetector
    from .harbor import HarborPackager
    from .quality_gates import ThreeGateEvaluator

    console.print(BANNER)
    resolved = RepositoryResolver().resolve_with_metadata(repo_input)
    repo_path = resolved.snapshot_path
    env_info = EnvironmentDetector(str(repo_path)).inspect()
    symbols = ASTScanner(str(repo_path)).scan()
    if not symbols:
        console.print("[bold red]No viable symbols found.[/bold red]")
        sys.exit(1)

    synthesizer = TaskSynthesizer(str(repo_path))
    verifier = MatrixVerifier(str(repo_path))
    packager = HarborPackager(output_dir)
    evaluator = ThreeGateEvaluator()

    archetypes = [
        TaskArchetype.FEATURE_ADDITION,
        TaskArchetype.EDGE_CASE_BUG_FIX,
        TaskArchetype.DATA_VALIDATION,
        TaskArchetype.PERF_OPTIMIZATION,
    ][: max(1, min(count, 4))]

    tbl = Table(title="Harbor v0.25.x 3-Gate Verification Results", header_style="bold cyan")
    tbl.add_column("Package")
    tbl.add_column("Lint (Gate 1)", justify="center")
    tbl.add_column("Oracle (Gate 2)", justify="center")
    tbl.add_column("Judge (Gate 3)", justify="center")
    tbl.add_column("Zip")

    for i, arch in enumerate(archetypes):
        sym = symbols[i % len(symbols)]
        req, sol = synthesizer.generate_task(sym, arch)
        val = verifier.verify_task(req, sol)
        pkg_dir = packager.export_harbor_package(
            req=req,
            sol=sol,
            repo_name=resolved.repo_name,
            baseline_repository=resolved.sanitized_locator,
            baseline_commit=resolved.commit_sha,
            primary_language=env_info.get("primary_language", "python"),
            test_framework=env_info.get("test_framework", "pytest"),
            regression_command=env_info.get("regression_command", "python -m pytest -q"),
            val_report=val,
        )
        zip_path = packager.export_zip(pkg_dir, pkg_dir.with_suffix(".zip"))
        gates = evaluator.evaluate_package(
            package_dir=pkg_dir,
            req=req,
            sol=sol,
            val_report=val,
            regression_command=env_info.get("regression_command", "python -m pytest -q"),
            baseline_test_count=len(env_info.get("baseline_test_files", [])),
        )
        tbl.add_row(
            pkg_dir.name,
            f"{gates.lint_result.passed_count}/{gates.lint_result.total_checks}",
            f"{gates.oracle_pre_reward:.1f} -> {gates.oracle_post_reward:.1f}",
            f"{gates.judge_report.overall_score:.2f}",
            zip_path.name,
        )
    console.print(tbl)


def run_lint_cli(package_path: str) -> None:
    from .harbor import HarborLinter

    res = HarborLinter().lint(package_path)
    tbl = Table(title=f"Harbor 20-Point Structural Lint ({res.passed_count}/{res.total_checks})", header_style="bold magenta")
    tbl.add_column("Check ID", style="cyan")
    tbl.add_column("Family")
    tbl.add_column("Status", justify="center")
    tbl.add_column("Detail")
    for c in res.checks:
        tbl.add_row(c.id, c.family, "[green]PASS[/green]" if c.passed else "[red]FAIL[/red]", c.detail)
    console.print(tbl)
    if not res.passed:
        sys.exit(1)


if __name__ == "__main__":
    main()
