import shutil
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from autoswe.api.app import create_app
from autoswe.artifacts import ArtifactAccessDeniedError, ArtifactClassification, ContentAddressedArtifactStore
from autoswe.config import config
from autoswe.evaluation import EvaluationRunner
from autoswe.models import FailureCategory
from autoswe.patcher import PatchSafetyError, validate_patch_paths
from autoswe.persistence import AuditEvent, Job, get_session


def _copy_sample_repo(tmp_path: Path) -> Path:
    src = Path(__file__).parent.parent / "target_repos" / "mini_ecommerce"
    dst = tmp_path / "mini_ecommerce"
    shutil.copytree(src, dst, ignore=shutil.ignore_patterns("__pycache__", ".pytest_cache", ".git"))
    return dst


def _setup_app(tmp_path: Path):
    db_url = f"sqlite:///{(tmp_path / 'sec.db').as_posix()}"
    app = create_app(
        database_url=db_url,
        artifact_store_dir=tmp_path / "artifacts",
        workspaces_dir=tmp_path / "workspaces",
        run_jobs_async=False,
    )
    return TestClient(app), db_url, app.state.artifact_store


def test_eval_worker_cannot_read_reference_solution_or_review(tmp_path: Path):
    repo_dir = _copy_sample_repo(tmp_path)
    client, _, store = _setup_app(tmp_path)
    admin_hdrs = {"X-AutoSWE-Role": "admin"}

    p = client.post(
        "/api/v1/projects",
        headers=admin_hdrs,
        json={"name": "acl-proj", "source": {"type": "local", "locator": str(repo_dir)}},
    ).json()
    pid = p["project_id"]
    client.post(
        f"/api/v1/projects/{pid}/tasks:generate",
        headers=admin_hdrs,
        json={"count": 1, "archetype": "feature_addition", "generation_mode": "deterministic"},
    )
    tasks = client.get(f"/api/v1/tasks?project_id={pid}", headers=admin_hdrs).json()["tasks"]
    task_id = tasks[0]["task_id"]
    tv_id = tasks[0]["current_version_id"]

    # eval_worker sees task spec & tests, NEVER reference_patch_diff
    eval_view = client.get(f"/api/v1/tasks/{task_id}/versions/1", headers={"X-AutoSWE-Role": "eval_worker"})
    assert eval_view.status_code == 200
    assert eval_view.json()["instruction_md"]
    assert eval_view.json()["test_code"]
    assert eval_view.json()["reference_patch_diff"] is None

    # eval_worker cannot export or review or run janitor
    assert client.post(f"/api/v1/task-versions/{tv_id}:export", headers={"X-AutoSWE-Role": "eval_worker"}, json={}).status_code == 403
    assert (
        client.post(
            f"/api/v1/task-versions/{tv_id}:review",
            headers={"X-AutoSWE-Role": "eval_worker"},
            json={"decision": "approve", "reason": "attempt"},
        ).status_code
        == 403
    )
    assert client.post("/api/v1/admin/janitor", headers={"X-AutoSWE-Role": "member"}).status_code == 403

    # Direct artifact store ACL guard
    stored = store.put_text("secret diff", classification=ArtifactClassification.REFERENCE_SOLUTION)
    with pytest.raises(ArtifactAccessDeniedError):
        store.get_text(stored.sha256, classification=ArtifactClassification.REFERENCE_SOLUTION, role="eval_worker")


def test_cross_org_tenant_isolation(tmp_path: Path):
    repo_dir = _copy_sample_repo(tmp_path)
    client, _, _ = _setup_app(tmp_path)

    p = client.post(
        "/api/v1/projects",
        headers={"X-AutoSWE-Role": "admin", "X-AutoSWE-Org": "org_alpha"},
        json={"name": "alpha-repo", "source": {"type": "local", "locator": str(repo_dir)}},
    ).json()
    pid = p["project_id"]

    # org_beta cannot access org_alpha's project
    res = client.get(f"/api/v1/projects/{pid}", headers={"X-AutoSWE-Role": "admin", "X-AutoSWE-Org": "org_beta"})
    assert res.status_code == 404


def test_strict_bearer_auth_gate(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    client, _, _ = _setup_app(tmp_path)
    monkeypatch.setattr(config, "auth_required", True)

    assert client.get("/api/v1/projects").status_code == 401
    assert client.get("/api/v1/projects", headers={"Authorization": "Bearer wrong-token"}).status_code == 401
    assert client.get("/api/v1/projects", headers={"Authorization": "Bearer autoswe-admin-dev"}).status_code == 200


def test_patch_path_traversal_and_git_guards(tmp_path: Path):
    repo_dir = _copy_sample_repo(tmp_path)

    unsafe_diffs = [
        "diff --git a/../../etc/passwd b/../../etc/passwd\n--- a/../../etc/passwd\n+++ b/../../etc/passwd\n",
        "diff --git a/.git/config b/.git/config\n--- a/.git/config\n+++ b/.git/config\n",
        "diff --git a//etc/shadow b//etc/shadow\n--- a//etc/shadow\n+++ b//etc/shadow\n",
        "diff --git a/C:/Windows/win.ini b/C:/Windows/win.ini\n--- a/C:/Windows/win.ini\n+++ b/C:/Windows/win.ini\n",
    ]
    for diff in unsafe_diffs:
        with pytest.raises(PatchSafetyError):
            validate_patch_paths(diff, repo_dir)

    runner = EvaluationRunner(prefer_docker=False, timeout_sec=15)
    outcome = runner.evaluate_submission(
        snapshot_dir=repo_dir,
        test_file_path="tests/test_cart.py",
        test_code="def test_ok(): assert True\n",
        candidate_patch_diff=unsafe_diffs[0],
    )
    assert outcome.passed is False
    assert outcome.failure_category == FailureCategory.PATCH_APPLY_ERROR


def test_unsafe_locators_rejected_and_secrets_redacted(tmp_path: Path):
    repo_dir = _copy_sample_repo(tmp_path)
    client, db_url, _ = _setup_app(tmp_path)
    admin_hdrs = {"X-AutoSWE-Role": "admin"}

    # Unsafe URI schemes rejected
    bad_file = client.post(
        "/api/v1/projects",
        headers=admin_hdrs,
        json={"name": "bad-file", "source": {"type": "local", "locator": "file:///etc/passwd"}},
    )
    assert bad_file.status_code == 400

    bad_http = client.post(
        "/api/v1/projects",
        headers=admin_hdrs,
        json={"name": "bad-http", "source": {"type": "git", "locator": "http://github.com/org/repo.git"}},
    )
    assert bad_http.status_code == 400

    # Git HTTPS URL with embedded credentials is redacted before storage
    cred_res = client.post(
        "/api/v1/projects",
        headers=admin_hdrs,
        json={"name": "cred-git", "source": {"type": "git", "locator": "https://alice:ghp_supersecret123@github.com/org/repo.git"}},
    )
    assert cred_res.status_code == 201
    assert "ghp_supersecret123" not in cred_res.json()["source_locator"]

    # Transient LLM API key header is never persisted in Job.payload_json or AuditEvent.metadata_json
    p = client.post(
        "/api/v1/projects",
        headers=admin_hdrs,
        json={"name": "secret-check", "source": {"type": "local", "locator": str(repo_dir)}},
    ).json()
    client.post(
        f"/api/v1/projects/{p['project_id']}/tasks:generate",
        headers={**admin_hdrs, "X-LLM-Provider": "deterministic", "X-LLM-API-Key": "sk-super-secret-do-not-store"},
        json={"count": 1, "generation_mode": "deterministic"},
    )
    with get_session(db_url) as session:
        jobs = list(session.query(Job).all())
        audits = list(session.query(AuditEvent).all())
        for j in jobs:
            assert "sk-super-secret-do-not-store" not in (j.payload_json or "")
        for a in audits:
            assert "sk-super-secret-do-not-store" not in (a.metadata_json or "")
