import datetime
import hashlib
import json
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional

from fastapi import Depends, FastAPI, Header, Request, Response
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import select, text

from ..artifacts import ArtifactClassification, ContentAddressedArtifactStore
from ..config import config
from ..core.errors import AutoSWEError, NotFoundError
from ..core.service import Actor, AutoSWEService
from ..core.state import JobState
from ..evaluation import MultiStepTrialRunner, aggregate_leaderboard
from ..jobs import JobOrchestrator
from ..observability import get_logger, metrics, request_context
from ..persistence import (
    AuditEvent,
    EnvironmentProfile,
    EvaluationCase,
    EvaluationRun,
    Job,
    JobEvent,
    RepositoryRevision,
    Task,
    TaskVersion,
    get_session,
    init_db,
)
from .dependencies import get_actor
from .schemas import (
    CreateEvaluationRequest,
    CreateProjectRequest,
    CreateTaskVersionEditRequest,
    CreateTrialRequest,
    DetectEnvironmentRequest,
    ExportTaskRequest,
    GenerateTasksRequest,
    ResolveRevisionRequest,
    ReviewTaskRequest,
)

logger = get_logger("api")


def _serialize_job(job: Job) -> Dict[str, Any]:
    return {
        "job_id": job.id,
        "project_id": job.project_id,
        "job_type": job.job_type,
        "state": job.state,
        "current_stage": job.current_stage,
        "idempotency_key": job.idempotency_key,
        "result": json.loads(job.result_json) if job.result_json else {},
        "error_code": job.error_code,
        "error_message": job.error_message,
        "created_at": job.created_at.isoformat() if job.created_at else None,
        "started_at": job.started_at.isoformat() if job.started_at else None,
        "finished_at": job.finished_at.isoformat() if job.finished_at else None,
    }


def create_app(
    database_url: Optional[str] = None,
    artifact_store_dir: Optional[str | Path] = None,
    workspaces_dir: Optional[str | Path] = None,
    run_jobs_async: bool = True,
) -> FastAPI:
    db_url = database_url or config.database_url
    art_dir = Path(artifact_store_dir or (config.data_dir / "artifacts")).resolve()
    ws_dir = Path(workspaces_dir or config.workspaces_dir).resolve()

    init_db(db_url)
    artifact_store = ContentAddressedArtifactStore(art_dir)
    orchestrator = JobOrchestrator(database_url=db_url, artifact_store=artifact_store)

    app = FastAPI(
        title="AutoSWE Control Plane API",
        version="1.0.0",
        description="Production coding-task synthesis, 3-stage verification, review curation, and isolated evaluation API.",
    )
    app.state.database_url = db_url
    app.state.artifact_store = artifact_store
    app.state.workspaces_dir = ws_dir
    app.state.orchestrator = orchestrator
    app.state.run_jobs_async = run_jobs_async

    @app.middleware("http")
    async def request_id_and_metrics_middleware(request: Request, call_next):  # type: ignore[no-untyped-def]
        req_id = request.headers.get("X-Request-ID") or f"req_{uuid.uuid4().hex[:12]}"
        request.state.request_id = req_id
        metrics.inc("http.requests_total")
        with request_context(request_id=req_id):
            response = await call_next(request)
            response.headers["X-Request-ID"] = req_id
            response.headers.setdefault("X-Content-Type-Options", "nosniff")
            response.headers.setdefault("X-Frame-Options", "DENY")
            response.headers.setdefault("Referrer-Policy", "no-referrer")
            response.headers.setdefault("Permissions-Policy", "geolocation=(), microphone=(), camera=()")
            return response

    @app.exception_handler(AutoSWEError)
    async def autoswe_error_handler(request: Request, exc: AutoSWEError) -> JSONResponse:
        req_id = getattr(request.state, "request_id", None)
        return JSONResponse(
            status_code=exc.status_code,
            content={
                "error": {
                    "code": exc.code,
                    "message": exc.message,
                    "request_id": req_id,
                    "details": exc.details,
                }
            },
        )

    @app.exception_handler(Exception)
    async def unhandled_error_handler(request: Request, exc: Exception) -> JSONResponse:
        req_id = getattr(request.state, "request_id", None)
        logger.exception("Unhandled API error", extra={"extra_fields": {"request_id": req_id}})
        msg = "Internal server error." if config.env == "production" else f"Internal server error: {exc}"
        return JSONResponse(
            status_code=500,
            content={
                "error": {
                    "code": "INTERNAL_ERROR",
                    "message": msg,
                    "request_id": req_id,
                    "details": {},
                }
            },
        )

    # ------------------------------------------------------------------
    # Health & Observability
    # ------------------------------------------------------------------
    @app.get("/healthz")
    def healthz() -> Dict[str, str]:
        return {"status": "ok", "service": "autoswe-control-plane"}

    @app.get("/readyz")
    def readyz() -> JSONResponse:
        try:
            with get_session(app.state.database_url) as session:
                session.execute(text("SELECT 1"))
            art_ok = app.state.artifact_store.blobs_dir.exists()
            return JSONResponse({"status": "ready" if art_ok else "degraded", "database": "ok", "artifacts": "ok" if art_ok else "missing"})
        except Exception as exc:
            return JSONResponse(status_code=503, content={"status": "unready", "error": str(exc)})

    @app.get("/metrics", response_class=PlainTextResponse)
    def prometheus_metrics() -> str:
        return metrics.to_prometheus()

    @app.get("/api/v1/metrics")
    def json_metrics(actor: Actor = Depends(get_actor)) -> Dict[str, Any]:
        return metrics.snapshot()

    @app.get("/api/v1/config")
    def runtime_config() -> Dict[str, Any]:
        """Non-secret runtime posture for the Web Control Console."""
        return {
            "env": config.env,
            "auth_required": config.auth_required,
            "default_org_id": config.default_org_id,
            "default_repo": str(config.default_repo),
            "prefer_docker": config.prefer_docker,
            "default_provider": config.provider,
            "default_model": config.model_name,
            "configured_env_providers": {
                "gemini": bool(config.gemini_api_key),
                "openai": bool(config.openai_api_key),
                "anthropic": bool(config.anthropic_api_key),
            },
        }

    # ------------------------------------------------------------------
    # Projects, Revisions & Environments
    # ------------------------------------------------------------------
    @app.post("/api/v1/projects", status_code=201)
    def create_project(body: CreateProjectRequest, actor: Actor = Depends(get_actor)) -> Dict[str, Any]:
        with get_session(app.state.database_url) as session:
            svc = AutoSWEService(session, app.state.artifact_store, app.state.workspaces_dir)
            proj = svc.create_project(
                actor=actor,
                name=body.name,
                source_type=body.source.type,
                source_locator=body.source.locator,
                retention_days=body.retention_days,
            )
            return {
                "project_id": proj.id,
                "name": proj.name,
                "source_type": proj.source_type,
                "source_locator": proj.source_locator,
                "retention_days": proj.retention_days,
                "created_at": proj.created_at.isoformat(),
            }

    @app.get("/api/v1/projects")
    def list_projects(actor: Actor = Depends(get_actor)) -> Dict[str, Any]:
        with get_session(app.state.database_url) as session:
            svc = AutoSWEService(session, app.state.artifact_store, app.state.workspaces_dir)
            projects = svc.list_projects(actor)
            items = []
            for p in projects:
                rev = session.scalar(
                    select(RepositoryRevision).where(RepositoryRevision.project_id == p.id).order_by(RepositoryRevision.fetched_at.desc())
                )
                task_count = len(session.scalars(select(Task.id).where(Task.project_id == p.id)).all())
                items.append({
                    "project_id": p.id,
                    "name": p.name,
                    "source_type": p.source_type,
                    "source_locator": p.source_locator,
                    "latest_commit": rev.commit_sha if rev else None,
                    "task_count": task_count,
                    "created_at": p.created_at.isoformat(),
                })
            return {"projects": items}

    @app.get("/api/v1/projects/{project_id}")
    def get_project_detail(project_id: str, actor: Actor = Depends(get_actor)) -> Dict[str, Any]:
        with get_session(app.state.database_url) as session:
            svc = AutoSWEService(session, app.state.artifact_store, app.state.workspaces_dir)
            proj = svc.get_project(actor, project_id)
            revs = list(session.scalars(select(RepositoryRevision).where(RepositoryRevision.project_id == proj.id).order_by(RepositoryRevision.fetched_at.desc())).all())
            envs = list(session.scalars(select(EnvironmentProfile).where(EnvironmentProfile.project_id == proj.id).order_by(EnvironmentProfile.created_at.desc())).all())
            tasks = list(session.scalars(select(Task).where(Task.project_id == proj.id).order_by(Task.created_at.desc())).all())
            return {
                "project_id": proj.id,
                "name": proj.name,
                "source_type": proj.source_type,
                "source_locator": proj.source_locator,
                "retention_days": proj.retention_days,
                "created_at": proj.created_at.isoformat(),
                "revisions": [
                    {
                        "revision_id": r.id,
                        "commit_sha": r.commit_sha,
                        "tree_digest": r.tree_digest,
                        "file_count": r.file_count,
                        "byte_size": r.byte_size,
                        "license_status": r.license_status,
                        "fetched_at": r.fetched_at.isoformat(),
                    }
                    for r in revs
                ],
                "environments": [
                    {
                        "environment_profile_id": e.id,
                        "revision_id": e.revision_id,
                        "runtime_name": e.runtime_name,
                        "runtime_version": e.runtime_version,
                        "manifests": json.loads(e.manifests_json),
                        "test_command": json.loads(e.test_command_json),
                        "confidence": e.confidence,
                        "confirmed": bool(e.confirmed_at),
                    }
                    for e in envs
                ],
                "tasks": [
                    {
                        "task_id": t.id,
                        "title": t.title,
                        "lifecycle_state": t.lifecycle_state,
                        "current_version_id": t.current_version_id,
                        "created_at": t.created_at.isoformat(),
                    }
                    for t in tasks
                ],
            }

    @app.delete("/api/v1/projects/{project_id}")
    def delete_project(project_id: str, actor: Actor = Depends(get_actor)) -> Dict[str, Any]:
        with get_session(app.state.database_url) as session:
            svc = AutoSWEService(session, app.state.artifact_store, app.state.workspaces_dir)
            proj = svc.soft_delete_project(actor, project_id)
            return {"project_id": proj.id, "deleted": True}

    @app.post("/api/v1/projects/{project_id}/revisions:resolve", status_code=202)
    def resolve_revision_job(
        project_id: str,
        body: Optional[ResolveRevisionRequest] = None,
        idempotency_key: Optional[str] = Header(default=None, alias="Idempotency-Key"),
        actor: Actor = Depends(get_actor),
    ) -> Dict[str, Any]:
        with get_session(app.state.database_url) as session:
            svc = AutoSWEService(session, app.state.artifact_store, app.state.workspaces_dir)
            svc.get_project(actor, project_id)
            job = app.state.orchestrator.enqueue_job(
                session=session,
                actor=actor,
                job_type="resolve_revision",
                project_id=project_id,
                payload={"revision": body.revision if body else None},
                idempotency_key=idempotency_key,
                run_async=app.state.run_jobs_async,
            )
            return _serialize_job(job)

    @app.post("/api/v1/projects/{project_id}/environment:detect", status_code=202)
    def detect_environment_job(
        project_id: str,
        body: Optional[DetectEnvironmentRequest] = None,
        idempotency_key: Optional[str] = Header(default=None, alias="Idempotency-Key"),
        actor: Actor = Depends(get_actor),
    ) -> Dict[str, Any]:
        with get_session(app.state.database_url) as session:
            svc = AutoSWEService(session, app.state.artifact_store, app.state.workspaces_dir)
            svc.get_project(actor, project_id)
            payload = body.model_dump() if body else {"confirm": True}
            job = app.state.orchestrator.enqueue_job(
                session=session,
                actor=actor,
                job_type="detect_environment",
                project_id=project_id,
                payload=payload,
                idempotency_key=idempotency_key,
                run_async=app.state.run_jobs_async,
            )
            return _serialize_job(job)

    @app.post("/api/v1/projects/{project_id}/tasks:generate", status_code=202)
    def generate_tasks_job(
        project_id: str,
        body: GenerateTasksRequest,
        idempotency_key: Optional[str] = Header(default=None, alias="Idempotency-Key"),
        x_llm_api_key: Optional[str] = Header(default=None, alias="X-LLM-API-Key"),
        x_llm_provider: Optional[str] = Header(default=None, alias="X-LLM-Provider"),
        actor: Actor = Depends(get_actor),
    ) -> Dict[str, Any]:
        with get_session(app.state.database_url) as session:
            svc = AutoSWEService(session, app.state.artifact_store, app.state.workspaces_dir)
            svc.get_project(actor, project_id)
            payload = body.model_dump()
            if x_llm_provider and x_llm_provider.strip():
                payload["provider"] = x_llm_provider.strip().lower()
            runtime_secrets = {"llm_api_key": x_llm_api_key.strip()} if x_llm_api_key and x_llm_api_key.strip() else None
            job = app.state.orchestrator.enqueue_job(
                session=session,
                actor=actor,
                job_type="generate_tasks",
                project_id=project_id,
                payload=payload,
                idempotency_key=idempotency_key,
                run_async=app.state.run_jobs_async,
                runtime_secrets=runtime_secrets,
            )
            return _serialize_job(job)

    # ------------------------------------------------------------------
    # Jobs & Events
    # ------------------------------------------------------------------
    @app.get("/api/v1/jobs")
    def list_jobs(actor: Actor = Depends(get_actor)) -> Dict[str, Any]:
        with get_session(app.state.database_url) as session:
            jobs = list(
                session.scalars(
                    select(Job).where(Job.organization_id == actor.org_id).order_by(Job.created_at.desc()).limit(50)
                ).all()
            )
            return {"jobs": [_serialize_job(j) for j in jobs]}

    @app.get("/api/v1/jobs/{job_id}")
    def get_job(job_id: str, actor: Actor = Depends(get_actor)) -> Dict[str, Any]:
        with get_session(app.state.database_url) as session:
            job = session.get(Job, job_id)
            if not job or job.organization_id != actor.org_id:
                raise NotFoundError(f"Job not found: {job_id}")
            return _serialize_job(job)

    @app.get("/api/v1/jobs/{job_id}/events")
    def get_job_events(job_id: str, after_sequence: int = 0, actor: Actor = Depends(get_actor)) -> Dict[str, Any]:
        with get_session(app.state.database_url) as session:
            job = session.get(Job, job_id)
            if not job or job.organization_id != actor.org_id:
                raise NotFoundError(f"Job not found: {job_id}")
            events = list(
                session.scalars(
                    select(JobEvent)
                    .where(JobEvent.job_id == job_id, JobEvent.sequence > after_sequence)
                    .order_by(JobEvent.sequence.asc())
                ).all()
            )
            return {
                "job_id": job_id,
                "events": [
                    {
                        "event_id": e.id,
                        "sequence": e.sequence,
                        "stage": e.stage,
                        "state": e.state,
                        "summary": e.summary,
                        "artifact_ids": json.loads(e.artifact_ids_json),
                        "occurred_at": e.occurred_at.isoformat(),
                    }
                    for e in events
                ],
            }

    @app.post("/api/v1/jobs/{job_id}:cancel", status_code=202)
    def cancel_job(job_id: str, actor: Actor = Depends(get_actor)) -> Dict[str, Any]:
        with get_session(app.state.database_url) as session:
            job = app.state.orchestrator.cancel_job(session, actor, job_id)
            return _serialize_job(job)

    # ------------------------------------------------------------------
    # Tasks, Versions, Validation, Review & Export
    # ------------------------------------------------------------------
    @app.get("/api/v1/tasks")
    def list_tasks(project_id: Optional[str] = None, actor: Actor = Depends(get_actor)) -> Dict[str, Any]:
        with get_session(app.state.database_url) as session:
            stmt = select(Task).where(Task.organization_id == actor.org_id)
            if project_id:
                stmt = stmt.where(Task.project_id == project_id)
            tasks = list(session.scalars(stmt.order_by(Task.created_at.desc())).all())
            items = []
            for t in tasks:
                tv = session.get(TaskVersion, t.current_version_id) if t.current_version_id else None
                items.append({
                    "task_id": t.id,
                    "project_id": t.project_id,
                    "title": t.title,
                    "lifecycle_state": t.lifecycle_state,
                    "current_version_id": t.current_version_id,
                    "version": tv.version_number if tv else 1,
                    "archetype": tv.archetype if tv else None,
                    "target_file": tv.target_file if tv else None,
                    "target_symbol": tv.target_symbol if tv else None,
                    "created_at": t.created_at.isoformat(),
                })
            return {"tasks": items}

    @app.get("/api/v1/tasks/{task_id}/versions/{version}")
    def get_task_version(task_id: str, version: int, actor: Actor = Depends(get_actor)) -> Dict[str, Any]:
        with get_session(app.state.database_url) as session:
            svc = AutoSWEService(session, app.state.artifact_store, app.state.workspaces_dir)
            return svc.get_task_version_view(actor, task_id, version)

    @app.post("/api/v1/tasks/{task_id}/versions", status_code=201)
    def create_task_version_edit(
        task_id: str,
        body: CreateTaskVersionEditRequest,
        actor: Actor = Depends(get_actor),
    ) -> Dict[str, Any]:
        with get_session(app.state.database_url) as session:
            svc = AutoSWEService(session, app.state.artifact_store, app.state.workspaces_dir)
            tv = svc.create_new_task_version(
                actor=actor,
                task_id=task_id,
                instruction_md=body.instruction_md,
                test_code=body.test_code,
                patch_diff=body.patch_diff,
            )
            return {
                "task_id": task_id,
                "task_version_id": tv.id,
                "version": tv.version_number,
                "lifecycle_state": tv.lifecycle_state,
                "input_digest": tv.input_digest,
            }

    @app.post("/api/v1/task-versions/{task_version_id}:validate", status_code=202)
    def validate_task_version(
        task_version_id: str,
        idempotency_key: Optional[str] = Header(default=None, alias="Idempotency-Key"),
        actor: Actor = Depends(get_actor),
    ) -> Dict[str, Any]:
        with get_session(app.state.database_url) as session:
            tv = session.get(TaskVersion, task_version_id)
            if not tv:
                raise NotFoundError(f"TaskVersion not found: {task_version_id}")
            task = session.get(Task, tv.task_id)
            if not task or task.organization_id != actor.org_id:
                raise NotFoundError(f"TaskVersion not found: {task_version_id}")
            job = app.state.orchestrator.enqueue_job(
                session=session,
                actor=actor,
                job_type="validate_task_version",
                project_id=task.project_id,
                payload={"task_version_id": task_version_id},
                idempotency_key=idempotency_key,
                run_async=app.state.run_jobs_async,
            )
            return _serialize_job(job)

    @app.post("/api/v1/task-versions/{task_version_id}:review")
    def review_task_version(
        task_version_id: str,
        body: ReviewTaskRequest,
        actor: Actor = Depends(get_actor),
    ) -> Dict[str, Any]:
        with get_session(app.state.database_url) as session:
            svc = AutoSWEService(session, app.state.artifact_store, app.state.workspaces_dir)
            rev = svc.review_task_version(actor, task_version_id, body.decision, body.reason)
            return {
                "review_id": rev.id,
                "task_version_id": rev.task_version_id,
                "decision": rev.decision,
                "reason": rev.reason,
                "reviewer_id": rev.reviewer_id,
                "created_at": rev.created_at.isoformat(),
            }

    @app.post("/api/v1/task-versions/{task_version_id}:export")
    def export_task_version(
        task_version_id: str,
        body: Optional[ExportTaskRequest] = None,
        actor: Actor = Depends(get_actor),
    ) -> Dict[str, Any]:
        with get_session(app.state.database_url) as session:
            svc = AutoSWEService(session, app.state.artifact_store, app.state.workspaces_dir)
            return svc.export_task_version(actor, task_version_id, include_solution=body.include_solution if body else True)

    @app.post("/api/v1/task-versions/{task_version_id}:export-harbor")
    def export_harbor_package(
        task_version_id: str,
        actor: Actor = Depends(get_actor),
    ) -> Dict[str, Any]:
        with get_session(app.state.database_url) as session:
            svc = AutoSWEService(session, app.state.artifact_store, app.state.workspaces_dir)
            return svc.export_harbor_package(actor, task_version_id)

    @app.get("/api/v1/task-versions/{task_version_id}/harbor.zip")
    def download_harbor_zip(
        task_version_id: str,
        actor: Actor = Depends(get_actor),
    ) -> Response:
        with get_session(app.state.database_url) as session:
            svc = AutoSWEService(session, app.state.artifact_store, app.state.workspaces_dir)
            filename, zip_bytes = svc.build_harbor_zip_bytes(actor, task_version_id)
            return Response(
                content=zip_bytes,
                media_type="application/zip",
                headers={"Content-Disposition": f'attachment; filename="{filename}"'},
            )

    # ------------------------------------------------------------------
    # Isolated Evaluation Runs
    # ------------------------------------------------------------------
    @app.post("/api/v1/evaluations", status_code=202)
    def create_evaluation(
        body: CreateEvaluationRequest,
        idempotency_key: Optional[str] = Header(default=None, alias="Idempotency-Key"),
        actor: Actor = Depends(get_actor),
    ) -> Dict[str, Any]:
        with get_session(app.state.database_url) as session:
            svc = AutoSWEService(session, app.state.artifact_store, app.state.workspaces_dir)
            svc.assert_role(actor, {"member", "reviewer", "admin"}, "launch evaluation")
            tv = session.get(TaskVersion, body.task_version_id)
            if not tv:
                raise NotFoundError(f"TaskVersion not found: {body.task_version_id}")
            task = session.get(Task, tv.task_id)
            if not task or task.organization_id != actor.org_id:
                raise NotFoundError(f"TaskVersion not found: {body.task_version_id}")

            cfg_digest = hashlib.sha256(
                json.dumps({"tv": tv.id, "agent": body.agent.model_dump(), "policy": body.scoring_policy}, sort_keys=True).encode("utf-8")
            ).hexdigest()

            eval_run = EvaluationRun(
                organization_id=actor.org_id,
                task_version_id=tv.id,
                agent_name=body.agent.name,
                agent_version=body.agent.version,
                scoring_policy=body.scoring_policy,
                state=JobState.QUEUED.value,
                config_digest=cfg_digest,
                created_by=actor.user_id,
            )
            session.add(eval_run)
            session.flush()
            eval_id = eval_run.id
            svc.record_audit(actor, "evaluation.created", "evaluation", eval_id, {"agent": body.agent.name, "task_version_id": tv.id})

            job = app.state.orchestrator.enqueue_job(
                session=session,
                actor=actor,
                job_type="run_evaluation",
                project_id=task.project_id,
                payload={
                    "evaluation_run_id": eval_id,
                    "task_version_id": tv.id,
                    "candidate_patch_diff": body.candidate_patch_diff,
                    "scoring_policy": body.scoring_policy,
                },
                idempotency_key=idempotency_key,
                run_async=app.state.run_jobs_async,
            )
            return {
                "evaluation_id": eval_id,
                "job_id": job.id,
                "state": job.state,
                "task_version_id": tv.id,
                "agent": body.agent.model_dump(),
            }

    @app.get("/api/v1/evaluations")
    def list_evaluations(actor: Actor = Depends(get_actor)) -> Dict[str, Any]:
        with get_session(app.state.database_url) as session:
            runs = list(
                session.scalars(
                    select(EvaluationRun).where(EvaluationRun.organization_id == actor.org_id).order_by(EvaluationRun.created_at.desc()).limit(50)
                ).all()
            )
            out = []
            for r in runs:
                case = session.scalar(select(EvaluationCase).where(EvaluationCase.evaluation_run_id == r.id))
                out.append({
                    "evaluation_id": r.id,
                    "task_version_id": r.task_version_id,
                    "agent_name": r.agent_name,
                    "agent_version": r.agent_version,
                    "scoring_policy": r.scoring_policy,
                    "state": r.state,
                    "result": case.result if case else None,
                    "failure_category": case.failure_category if case else None,
                    "score": json.loads(case.score_json) if case else None,
                    "created_at": r.created_at.isoformat(),
                })
            return {"evaluations": out}

    @app.get("/api/v1/evaluations/{evaluation_id}")
    def get_evaluation(evaluation_id: str, actor: Actor = Depends(get_actor)) -> Dict[str, Any]:
        with get_session(app.state.database_url) as session:
            svc = AutoSWEService(session, app.state.artifact_store, app.state.workspaces_dir)
            r = session.get(EvaluationRun, evaluation_id)
            if not r or r.organization_id != actor.org_id:
                raise NotFoundError(f"EvaluationRun not found: {evaluation_id}")
            case = session.scalar(select(EvaluationCase).where(EvaluationCase.evaluation_run_id == r.id))
            evidence = None
            if case and case.evidence_artifact_id:
                evidence = json.loads(svc.read_artifact_text(actor, case.evidence_artifact_id))
            return {
                "evaluation_id": r.id,
                "task_version_id": r.task_version_id,
                "agent_name": r.agent_name,
                "agent_version": r.agent_version,
                "scoring_policy": r.scoring_policy,
                "state": r.state,
                "config_digest": r.config_digest,
                "result": case.result if case else None,
                "failure_category": case.failure_category if case else None,
                "score": json.loads(case.score_json) if case else None,
                "evidence": evidence,
                "created_at": r.created_at.isoformat(),
                "finished_at": r.finished_at.isoformat() if r.finished_at else None,
            }

    @app.post("/api/v1/trials", status_code=201)
    def run_multi_step_trial(
        body: CreateTrialRequest,
        actor: Actor = Depends(get_actor),
    ) -> Dict[str, Any]:
        with get_session(app.state.database_url) as session:
            svc = AutoSWEService(session, app.state.artifact_store, app.state.workspaces_dir)
            svc.assert_role(actor, {"member", "reviewer", "admin"}, "launch multi-step trial")
            tv = session.get(TaskVersion, body.task_version_id)
            if not tv:
                raise NotFoundError(f"TaskVersion not found: {body.task_version_id}")
            task = session.get(Task, tv.task_id)
            if not task or task.organization_id != actor.org_id:
                raise NotFoundError(f"TaskVersion not found: {body.task_version_id}")
            rev = session.get(RepositoryRevision, tv.revision_id)
            if not rev:
                raise NotFoundError("Associated RepositoryRevision missing")

            eval_actor = Actor(user_id=actor.user_id, org_id=actor.org_id, role="eval_worker", request_id=actor.request_id)
            test_code = svc.read_artifact_text(eval_actor, tv.tests_artifact_id)
            test_file_path = tv.test_file_path
            snapshot_path = rev.snapshot_path
            project_id = task.project_id

        trial_runner = MultiStepTrialRunner(prefer_docker=config.prefer_docker, timeout_sec=config.timeout_seconds)
        outcome = trial_runner.run_trial(
            task_version_id=body.task_version_id,
            snapshot_dir=snapshot_path,
            test_file_path=test_file_path,
            test_code=test_code,
            candidate_patch_diff=body.candidate_patch_diff,
            agent_name=body.agent.name,
            agent_version=body.agent.version,
            step_patches=body.step_patches or None,
        )

        with get_session(app.state.database_url) as session:
            svc = AutoSWEService(session, app.state.artifact_store, app.state.workspaces_dir)
            cfg_digest = hashlib.sha256(
                json.dumps({"tv": body.task_version_id, "agent": body.agent.model_dump(), "policy": "harbor_v1"}, sort_keys=True).encode("utf-8")
            ).hexdigest()
            eval_run = EvaluationRun(
                organization_id=actor.org_id,
                task_version_id=body.task_version_id,
                agent_name=body.agent.name,
                agent_version=body.agent.version,
                scoring_policy="harbor_v1",
                state=JobState.SUCCEEDED.value,
                config_digest=cfg_digest,
                created_by=actor.user_id,
                finished_at=datetime.datetime.now(datetime.timezone.utc),
            )
            session.add(eval_run)
            session.flush()
            sub_art = svc._store_artifact(actor, project_id, body.candidate_patch_diff, ArtifactClassification.EVALUATION_SUBMISSION, "text/x-diff")
            ev_art = svc._store_artifact(actor, project_id, json.dumps(outcome.to_dict(), indent=2), ArtifactClassification.VALIDATION_LOG, "application/json")
            passed = (not outcome.early_stopped) and outcome.trial_reward >= 0.5
            case = EvaluationCase(
                evaluation_run_id=eval_run.id,
                submission_artifact_id=sub_art.id,
                result="passed" if passed else "failed",
                failure_category=outcome.steps[-1].failure_category if outcome.steps else "NONE",
                score_json=json.dumps({
                    "score": outcome.trial_reward,
                    "early_stopped": outcome.early_stopped,
                    "stopped_at_step": outcome.stopped_at_step,
                    "steps": len(outcome.steps),
                }),
                evidence_artifact_id=ev_art.id,
            )
            session.add(case)
            svc.record_audit(actor, "trial.completed", "evaluation", eval_run.id, {"reward": outcome.trial_reward, "early_stopped": outcome.early_stopped})
            return {
                "trial_id": eval_run.id,
                **outcome.to_dict(),
            }

    @app.get("/api/v1/leaderboard")
    def get_leaderboard(actor: Actor = Depends(get_actor)) -> Dict[str, Any]:
        with get_session(app.state.database_url) as session:
            runs = list(
                session.scalars(
                    select(EvaluationRun).where(EvaluationRun.organization_id == actor.org_id).order_by(EvaluationRun.created_at.desc())
                ).all()
            )
            records: List[Dict[str, Any]] = []
            for r in runs:
                case = session.scalar(select(EvaluationCase).where(EvaluationCase.evaluation_run_id == r.id))
                score_data = json.loads(case.score_json) if case and case.score_json else {}
                records.append({
                    "agent_name": r.agent_name,
                    "task_version_id": r.task_version_id,
                    "score": float(score_data.get("score", 0.0)),
                    "passed": (case.result == "passed") if case else False,
                    "early_stopped": bool(score_data.get("early_stopped", False)),
                })
            return aggregate_leaderboard(records)

    # ------------------------------------------------------------------
    # Audit & Janitor
    # ------------------------------------------------------------------
    @app.get("/api/v1/audit-events")
    def list_audit_events(actor: Actor = Depends(get_actor)) -> Dict[str, Any]:
        with get_session(app.state.database_url) as session:
            events = list(
                session.scalars(
                    select(AuditEvent).where(AuditEvent.organization_id == actor.org_id).order_by(AuditEvent.created_at.desc()).limit(100)
                ).all()
            )
            return {
                "audit_events": [
                    {
                        "id": e.id,
                        "actor_id": e.actor_id,
                        "action": e.action,
                        "target_type": e.target_type,
                        "target_id": e.target_id,
                        "request_id": e.request_id,
                        "metadata": json.loads(e.metadata_json),
                        "created_at": e.created_at.isoformat(),
                    }
                    for e in events
                ]
            }

    @app.post("/api/v1/admin/janitor")
    def run_janitor(actor: Actor = Depends(get_actor)) -> Dict[str, int]:
        with get_session(app.state.database_url) as session:
            svc = AutoSWEService(session, app.state.artifact_store, app.state.workspaces_dir)
            return svc.run_janitor(actor)

    # ------------------------------------------------------------------
    # Web Control Console UI
    # ------------------------------------------------------------------
    web_dir = Path(__file__).parent.parent / "web" / "static"
    if web_dir.exists():
        app.mount("/static", StaticFiles(directory=str(web_dir)), name="static")

        @app.get("/", include_in_schema=False)
        def serve_console() -> Response:
            index_file = web_dir / "index.html"
            if index_file.exists():
                return FileResponse(str(index_file))
            return JSONResponse({"service": "AutoSWE Control Plane", "docs": "/docs"})

    return app


app = create_app()
