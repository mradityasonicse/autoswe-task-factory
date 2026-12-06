import json
import shutil
from pathlib import Path

from fastapi.testclient import TestClient

from autoswe.api.app import create_app
from autoswe.core.service import Actor
from autoswe.jobs import JobOrchestrator
from autoswe.persistence import Job, get_session


def _copy_sample_repo(tmp_path: Path) -> Path:
    src = Path(__file__).parent.parent / "target_repos" / "mini_ecommerce"
    dst = tmp_path / "mini_ecommerce"
    shutil.copytree(src, dst, ignore=shutil.ignore_patterns("__pycache__", ".pytest_cache", ".git"))
    return dst


def _make_client(tmp_path: Path) -> tuple[TestClient, str]:
    db_path = tmp_path / "control_plane.db"
    db_url = f"sqlite:///{db_path.as_posix()}"
    app = create_app(
        database_url=db_url,
        artifact_store_dir=tmp_path / "artifacts",
        workspaces_dir=tmp_path / "workspaces",
        run_jobs_async=False,
    )
    return TestClient(app), db_url


def test_control_plane_ui_and_health_endpoints(tmp_path: Path):
    client, _ = _make_client(tmp_path)

    r_root = client.get("/")
    assert r_root.status_code == 200
    assert "AutoSWE" in r_root.text
    assert 'value="perf_optimization"' in r_root.text
    assert r_root.headers.get("X-Content-Type-Options") == "nosniff"
    assert r_root.headers.get("X-Frame-Options") == "DENY"

    r_css = client.get("/static/styles.css")
    assert r_css.status_code == 200

    r_js = client.get("/static/app.js")
    assert r_js.status_code == 200

    assert client.get("/healthz").json()["status"] == "ok"
    assert client.get("/readyz").json()["status"] == "ready"
    assert "http_requests_total" in client.get("/metrics").text
    cfg = client.get("/api/v1/config").json()
    assert "auth_required" in cfg
    assert "configured_env_providers" in cfg


def test_end_to_end_task_curation_export_and_evaluation(tmp_path: Path):
    repo_dir = _copy_sample_repo(tmp_path)
    client, _ = _make_client(tmp_path)
    admin_hdrs = {"X-AutoSWE-Role": "admin"}

    # 1. Create project
    p_res = client.post(
        "/api/v1/projects",
        headers=admin_hdrs,
        json={
            "name": "mini-ecom-e2e",
            "source": {"type": "local", "locator": str(repo_dir)},
            "retention_days": 30,
        },
    )
    assert p_res.status_code == 201, p_res.text
    project_id = p_res.json()["project_id"]

    # 2. Pin revision
    rev_job = client.post(f"/api/v1/projects/{project_id}/revisions:resolve", headers=admin_hdrs, json={})
    assert rev_job.status_code == 202, rev_job.text
    assert rev_job.json()["state"] == "succeeded"

    # 3. Detect environment
    env_job = client.post(
        f"/api/v1/projects/{project_id}/environment:detect",
        headers=admin_hdrs,
        json={"confirm": True},
    )
    assert env_job.status_code == 202, env_job.text
    assert env_job.json()["state"] == "succeeded"

    detail = client.get(f"/api/v1/projects/{project_id}", headers=admin_hdrs).json()
    assert len(detail["revisions"]) == 1
    assert len(detail["environments"]) == 1
    assert detail["environments"][0]["confirmed"] is True

    # 4. Generate tasks with Idempotency-Key deduplication
    gen_hdrs = {**admin_hdrs, "Idempotency-Key": "idem-gen-1"}
    gen_res_1 = client.post(
        f"/api/v1/projects/{project_id}/tasks:generate",
        headers=gen_hdrs,
        json={"count": 1, "archetype": "feature_addition", "generation_mode": "deterministic"},
    )
    assert gen_res_1.status_code == 202, gen_res_1.text
    gen_res_2 = client.post(
        f"/api/v1/projects/{project_id}/tasks:generate",
        headers=gen_hdrs,
        json={"count": 1, "archetype": "feature_addition", "generation_mode": "deterministic"},
    )
    assert gen_res_1.json()["job_id"] == gen_res_2.json()["job_id"]
    assert gen_res_1.json()["state"] == "succeeded"

    events_res = client.get(f"/api/v1/jobs/{gen_res_1.json()['job_id']}/events", headers=admin_hdrs)
    assert events_res.status_code == 200
    assert len(events_res.json()["events"]) >= 3

    # 5. Inspect task version & 3-step matrix
    tasks = client.get(f"/api/v1/tasks?project_id={project_id}", headers=admin_hdrs).json()["tasks"]
    assert len(tasks) == 1
    task_id = tasks[0]["task_id"]
    tv1_id = tasks[0]["current_version_id"]
    assert tasks[0]["lifecycle_state"] == "needs_review"

    v1 = client.get(f"/api/v1/tasks/{task_id}/versions/1", headers=admin_hdrs).json()
    assert v1["validation"]["status"] == "valid"
    assert v1["validation"]["report"]["is_valid"] is True
    assert v1["reference_patch_diff"]

    # 6. Create immutable v2 edit & re-validate
    v2_res = client.post(
        f"/api/v1/tasks/{task_id}/versions",
        headers=admin_hdrs,
        json={"instruction_md": v1["instruction_md"] + "\n\nReviewed spec note."},
    )
    assert v2_res.status_code == 201, v2_res.text
    tv2_id = v2_res.json()["task_version_id"]
    assert v2_res.json()["version"] == 2

    val_res = client.post(f"/api/v1/task-versions/{tv2_id}:validate", headers=admin_hdrs)
    assert val_res.status_code == 202
    assert val_res.json()["state"] == "succeeded"

    # 7. Reviewer approve & export bundle
    rev_res = client.post(
        f"/api/v1/task-versions/{tv2_id}:review",
        headers={"X-AutoSWE-Role": "reviewer"},
        json={"decision": "approve", "reason": "3-step matrix verified cleanly."},
    )
    assert rev_res.status_code == 200, rev_res.text

    exp_with = client.post(
        f"/api/v1/task-versions/{tv2_id}:export",
        headers=admin_hdrs,
        json={"include_solution": True},
    ).json()
    assert exp_with["patch_diff"] is not None
    assert exp_with["schema_version"] == "swe_bench_v1"

    exp_without = client.post(
        f"/api/v1/task-versions/{tv2_id}:export",
        headers=admin_hdrs,
        json={"include_solution": False},
    ).json()
    assert exp_without["patch_diff"] is None

    # 8. Isolated evaluations: passing patch vs failing empty patch
    eval_pass = client.post(
        "/api/v1/evaluations",
        headers=admin_hdrs,
        json={
            "task_version_id": tv2_id,
            "agent": {"type": "external", "name": "gold-agent", "version": "1.0"},
            "candidate_patch_diff": v1["reference_patch_diff"],
            "scoring_policy": "tests_v1",
        },
    )
    assert eval_pass.status_code == 202, eval_pass.text
    pass_detail = client.get(f"/api/v1/evaluations/{eval_pass.json()['evaluation_id']}", headers=admin_hdrs).json()
    assert pass_detail["result"] == "passed"
    assert pass_detail["score"]["score"] == 1.0

    eval_fail = client.post(
        "/api/v1/evaluations",
        headers=admin_hdrs,
        json={
            "task_version_id": tv2_id,
            "agent": {"type": "external", "name": "noop-agent", "version": "1.0"},
            "candidate_patch_diff": "",
            "scoring_policy": "tests_v1",
        },
    )
    assert eval_fail.status_code == 202
    fail_detail = client.get(f"/api/v1/evaluations/{eval_fail.json()['evaluation_id']}", headers=admin_hdrs).json()
    assert fail_detail["result"] == "failed"
    assert fail_detail["score"]["score"] == 0.0

    # 9. Janitor & audit ledger
    jan_res = client.post("/api/v1/admin/janitor", headers=admin_hdrs)
    assert jan_res.status_code == 200
    assert "deleted_records" in jan_res.json()

    audits = client.get("/api/v1/audit-events", headers=admin_hdrs).json()["audit_events"]
    actions = {a["action"] for a in audits}
    assert {"project.created", "task_version.approved", "task_version.exported", "admin.janitor"}.issubset(actions)


def test_worker_process_pending_jobs(tmp_path: Path):
    repo_dir = _copy_sample_repo(tmp_path)
    db_url = f"sqlite:///{(tmp_path / 'worker.db').as_posix()}"
    app = create_app(
        database_url=db_url,
        artifact_store_dir=tmp_path / "artifacts",
        workspaces_dir=tmp_path / "workspaces",
        run_jobs_async=False,
    )
    client = TestClient(app)
    p = client.post(
        "/api/v1/projects",
        headers={"X-AutoSWE-Role": "admin"},
        json={"name": "worker-proj", "source": {"type": "local", "locator": str(repo_dir)}},
    ).json()

    # Manually insert a queued job (simulating decoupled queue mode)
    with get_session(db_url) as session:
        job = Job(
            organization_id="org_default",
            project_id=p["project_id"],
            job_type="resolve_revision",
            state="queued",
            current_stage="queued",
            payload_json=json.dumps({}),
            created_by="usr_admin",
        )
        session.add(job)
        session.commit()
        job_id = job.id

    orchestrator = JobOrchestrator(database_url=db_url, artifact_store=app.state.artifact_store)
    processed = orchestrator.process_pending_jobs()
    assert processed == 1

    job_res = client.get(f"/api/v1/jobs/{job_id}", headers={"X-AutoSWE-Role": "admin"}).json()
    assert job_res["state"] == "succeeded"


def test_large_binary_file_and_no_baseline_tests_repo(tmp_path: Path):
    repo_dir = tmp_path / "ml_repo"
    (repo_dir / "src").mkdir(parents=True)
    (repo_dir / "models").mkdir(parents=True)
    (repo_dir / "src" / "detector.py").write_text(
        "from __future__ import annotations\n\nclass VoiceDetector:\n    def score(self, x: float) -> float:\n        return x\n",
        encoding="utf-8",
    )
    # 6 MB binary artifact (> FULL_HASH_THRESHOLD_BYTES) should not break ingestion
    (repo_dir / "models" / "weights.onnx").write_bytes(b"\x00" * (6 * 1024 * 1024))

    client, _ = _make_client(tmp_path)
    admin_hdrs = {"X-AutoSWE-Role": "admin"}
    p = client.post(
        "/api/v1/projects",
        headers=admin_hdrs,
        json={"name": "ml-repo", "source": {"type": "local", "locator": str(repo_dir)}},
    ).json()
    gen = client.post(
        f"/api/v1/projects/{p['project_id']}/tasks:generate",
        headers=admin_hdrs,
        json={"count": 1, "archetype": "feature_addition", "generation_mode": "deterministic"},
    )
    assert gen.status_code == 202
    assert gen.json()["state"] == "succeeded"
    tasks = client.get(f"/api/v1/tasks?project_id={p['project_id']}", headers=admin_hdrs).json()["tasks"]
    assert len(tasks) == 1
    assert tasks[0]["lifecycle_state"] == "needs_review"
