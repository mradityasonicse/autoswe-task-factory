import sys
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

    # Command: scan
    scan_parser = subparsers.add_parser("scan", help="Scan a target repository and list candidates")
    scan_parser.add_argument("--repo", type=str, default="./target_repos/mini_ecommerce", help="Target repository path or GitHub URL")

    args = parser.parse_args()

    if not args.command or args.command == "run":
        repo_input = getattr(args, "repo", "./target_repos/mini_ecommerce")
        count = getattr(args, "count", 4)
        output_dir = getattr(args, "output", "./output_tasks")
        run_pipeline(repo_input, count, output_dir)
    elif args.command == "scan":
        run_scan(args.repo)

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

def run_pipeline(repo_input: str, count: int, output_dir: str):
    console.print(BANNER)
    
    # 0. Repository Resolution
    with console.status("[bold green]Resolving repository (Local path / Git clone / Zip)...", spinner="earth"):
        resolver = RepositoryResolver()
        repo_path, repo_name = resolver.resolve(repo_input)

    console.print(Panel(
        f"[bold]Resolved Repository:[/bold] {repo_path} ({repo_name})\n"
        f"[bold]Tasks to Generate:[/bold] {count} (Covering 4 Archetypes)\n"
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
        
        # Pick symbol
        sym = symbols[(i - 1) % len(symbols)]
        
        # Synthesize
        with console.status(f"[bold cyan]Synthesizing requirement & reference patch...", spinner="arc"):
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

if __name__ == "__main__":
    main()
