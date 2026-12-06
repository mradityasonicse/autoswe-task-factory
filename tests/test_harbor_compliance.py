import io
import shutil
import zipfile
from pathlib import Path

from fastapi.testclient import TestClient

from autoswe.api.app import create_app
from autoswe.env_detector import EnvironmentDetector
from autoswe.evaluation import MultiStepTrialRunner, aggregate_leaderboard
from autoswe.harbor import HarborLinter, HarborPackager
from autoswe.models import TaskArchetype
from autoswe.quality_gates import ThreeGateEvaluator
from autoswe.scanner import ASTScanner
from autoswe.generator import TaskSynthesizer
from autoswe.verifier import MatrixVerifier


def _copy_sample_repo(tmp_path: Path) -> Path:
    src = Path(__file__).parent.parent / "target_repos" / "mini_ecommerce"
    dst = tmp_path / "mini_ecommerce"
    shutil.copytree(src, dst, ignore=shutil.ignore_patterns("__pycache__", ".pytest_cache", ".git"))
    return dst


def test_harbor_package_17_files_and_20_point_lint(tmp_path: Path):
    repo_dir = _copy_sample_repo(tmp_path)
    env_info = EnvironmentDetector(str(repo_dir)).inspect()
    assert env_info["primary_language"] == "python"
    assert env_info["test_framework"] == "pytest"
    assert "tests/" in env_info["regression_command"]

    symbols = ASTScanner(str(repo_dir)).scan()
    target = [s for s in symbols if s.symbol_type == "class"][0]
    req, sol = TaskSynthesizer(str(repo_dir)).generate_task(target, TaskArchetype.FEATURE_ADDITION)
    val = MatrixVerifier(str(repo_dir)).verify_task(req, sol)
    assert val.is_valid

    packager = HarborPackager(tmp_path / "harbor_out")
    pkg_dir = packager.export_harbor_package(
        req=req,
        sol=sol,
        repo_name="mini_ecommerce",
        baseline_repository="https://github.com/example/mini_ecommerce",
        baseline_commit="0123456789abcdef0123456789abcdef01234567",
        primary_language="python",
        test_framework="pytest",
        regression_command=env_info["regression_command"],
        val_report=val,
    )

    files = [p for p in pkg_dir.rglob("*") if p.is_file()]
    assert len(files) == 17

    linter = HarborLinter()
    lint_res = linter.lint(pkg_dir)
    assert lint_res.total_checks == 20
    assert lint_res.passed_count == 20
    assert lint_res.passed is True

    # 3-Gate Evaluation (Lint + Real Oracle + Quality Judge)
    gates = ThreeGateEvaluator().evaluate_package(
        package_dir=pkg_dir,
        req=req,
        sol=sol,
        val_report=val,
        regression_command=env_info["regression_command"],
        baseline_test_count=len(env_info["baseline_test_files"]),
    )
    assert gates.all_gates_passed is True
    assert gates.oracle_pre_reward == 0.0
    assert gates.oracle_post_reward == 1.0
    assert gates.judge_report.overall_score >= 0.75

    # Verify linter catches trivial/broken step test (19/20)
    step1_test = pkg_dir / "steps" / "step-1" / "tests" / "test_feature_step-1.py"
    step1_test.write_text("# trivial\npass\n", encoding="utf-8")
    degraded = linter.lint(pkg_dir)
    assert degraded.passed is False
    assert degraded.passed_count == 19


def test_harbor_polyglot_typescript_and_cpp_emission(tmp_path: Path):
    repo_dir = _copy_sample_repo(tmp_path)
    symbols = ASTScanner(str(repo_dir)).scan()
    req, sol = TaskSynthesizer(str(repo_dir)).generate_task(symbols[0], TaskArchetype.FEATURE_ADDITION)
    packager = HarborPackager(tmp_path / "poly_harbor")

    for lang, fw in (("typescript", "vitest"), ("cpp", "ctest")):
        pkg = packager.export_harbor_package(
            req=req,
            sol=sol,
            repo_name=f"demo_{lang}",
            baseline_repository=f"https://github.com/org/demo_{lang}",
            baseline_commit="abcdef0123456789abcdef0123456789abcdef01",
            primary_language=lang,
            test_framework=fw,
            regression_command="npx vitest run" if lang == "typescript" else "ctest --test-dir build",
        )
        lint_res = HarborLinter().lint(pkg)
        assert lint_res.passed_count == 20, f"{lang} failed lint: {lint_res.to_dict()}"


def test_multistep_trial_min_reward_gating_and_api_endpoints(tmp_path: Path):
    repo_dir = _copy_sample_repo(tmp_path)
    db_url = f"sqlite:///{(tmp_path / 'harbor_api.db').as_posix()}"
    app = create_app(
        database_url=db_url,
        artifact_store_dir=tmp_path / "artifacts",
        workspaces_dir=tmp_path / "workspaces",
        run_jobs_async=False,
    )
    client = TestClient(app)
    hdrs = {"X-AutoSWE-Role": "admin"}

    proj = client.post("/api/v1/projects", headers=hdrs, json={"name": "harbor-e2e", "source": {"type": "local", "locator": str(repo_dir)}}).json()
    pid = proj["project_id"]
    client.post(f"/api/v1/projects/{pid}/tasks:generate", headers=hdrs, json={"count": 1, "archetype": "feature_addition", "generation_mode": "deterministic"})
    tasks = client.get(f"/api/v1/tasks?project_id={pid}", headers=hdrs).json()["tasks"]
    task_id = tasks[0]["task_id"]
    tv_id = tasks[0]["current_version_id"]
    view = client.get(f"/api/v1/tasks/{task_id}/versions/1", headers=hdrs).json()

    # Export Harbor package + 3-Gate report
    exp = client.post(f"/api/v1/task-versions/{tv_id}:export-harbor", headers=hdrs)
    assert exp.status_code == 200, exp.text
    exp_json = exp.json()
    assert exp_json["harbor_version"] == "0.25.x"
    assert exp_json["quality_gates"]["gate_1_lint"]["passed_count"] == 20
    assert exp_json["quality_gates"]["all_gates_passed"] is True

    # Download Harbor zip
    zres = client.get(f"/api/v1/task-versions/{tv_id}/harbor.zip", headers=hdrs)
    assert zres.status_code == 200
    assert zres.headers["content-type"] == "application/zip"
    with zipfile.ZipFile(io.BytesIO(zres.content), "r") as zf:
        assert len(zf.namelist()) == 17

    # Run full passing multi-step trial
    t_pass = client.post(
        "/api/v1/trials",
        headers=hdrs,
        json={
            "task_version_id": tv_id,
            "agent": {"type": "external", "name": "gold-agent", "version": "1.0"},
            "candidate_patch_diff": view["reference_patch_diff"],
        },
    )
    assert t_pass.status_code == 201, t_pass.text
    tp = t_pass.json()
    assert tp["early_stopped"] is False
    assert len(tp["steps"]) == 3
    assert tp["trial_reward"] >= 0.9

    # Run empty-patch trial -> triggers step-1 min_reward early-stop gate (< 0.5)
    t_stop = client.post(
        "/api/v1/trials",
        headers=hdrs,
        json={
            "task_version_id": tv_id,
            "agent": {"type": "external", "name": "weak-agent", "version": "1.0"},
            "candidate_patch_diff": "",
        },
    )
    assert t_stop.status_code == 201
    ts = t_stop.json()
    assert ts["early_stopped"] is True
    assert ts["stopped_at_step"] == "step-1"
    assert len(ts["steps"]) == 1

    # Check aggregated leaderboard
    lb = client.get("/api/v1/leaderboard", headers=hdrs)
    assert lb.status_code == 200
    agents = {a["agent_name"]: a for a in lb.json()["agents"]}
    assert agents["gold-agent"]["pass_rate"] == 1.0
    assert agents["weak-agent"]["early_stops"] == 1

    # Direct unit verification of MultiStepTrialRunner + aggregate_leaderboard
    agg = aggregate_leaderboard([{"agent_name": "a1", "task_version_id": tv_id, "score": 0.9, "passed": True, "early_stopped": False}])
    assert agg["agents"][0]["mean_reward"] == 0.9
