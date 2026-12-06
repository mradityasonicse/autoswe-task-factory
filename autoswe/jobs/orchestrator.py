import datetime
import json
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Dict, List, Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..artifacts import ArtifactClassification, ContentAddressedArtifactStore
from ..bug_injector import BugCategory
from ..config import config
from ..core.errors import ConflictError, InvalidRequestError, NotFoundError
from ..core.service import Actor, AutoSWEService
from ..core.state import JobState, StageState, TaskLifecycleState, can_transition_job
from ..evaluation import EvaluationRunner
from ..generator import TaskSynthesizer
from ..models import FailureCategory, TaskArchetype, TaskRequirement, TaskSolution
from ..observability import get_logger, metrics, request_context
from ..persistence import (
    EvaluationCase,
    EvaluationRun,
    Job,
    JobAttempt,
    JobEvent,
    JobStageRun,
    RepositoryRevision,
    Task,
    TaskVersion,
    get_session,
)
from ..scanner import ASTScanner
from ..verifier import MatrixVerifier

logger = get_logger("jobs.orchestrator")


def _utcnow() -> datetime.datetime:
    return datetime.datetime.now(datetime.timezone.utc)


class JobOrchestrator:
    """Durable background job orchestrator backed by SQLAlchemy + ThreadPoolExecutor."""

    def __init__(
        self,
        database_url: Optional[str] = None,
        artifact_store: Optional[ContentAddressedArtifactStore] = None,
        max_workers: Optional[int] = None,
    ):
        self.database_url = database_url or config.database_url
        self.artifact_store = artifact_store or ContentAddressedArtifactStore(config.data_dir / "artifacts")
        self.executor = ThreadPoolExecutor(max_workers=max_workers or config.max_concurrent_jobs, thread_name_prefix="autoswe-worker")
        self._cancel_flags: Dict[str, threading.Event] = {}
        self._runtime_secrets: Dict[str, Dict[str, str]] = {}
        self._lock = threading.Lock()

    def _get_cancel_flag(self, job_id: str) -> threading.Event:
        with self._lock:
            if job_id not in self._cancel_flags:
                self._cancel_flags[job_id] = threading.Event()
            return self._cancel_flags[job_id]

    def enqueue_job(
        self,
        session: Session,
        actor: Actor,
        job_type: str,
        project_id: Optional[str],
        payload: Dict[str, Any],
        idempotency_key: Optional[str] = None,
        run_async: bool = True,
        runtime_secrets: Optional[Dict[str, str]] = None,
    ) -> Job:
        if idempotency_key:
            existing = session.scalar(
                select(Job).where(
                    Job.organization_id == actor.org_id,
                    Job.job_type == job_type,
                    Job.idempotency_key == idempotency_key,
                )
            )
            if existing:
                return existing

        # Strip any accidental secret fields from persisted payload_json
        safe_payload = {k: v for k, v in payload.items() if "api_key" not in k.lower() and "secret" not in k.lower() and "token" not in k.lower()}

        job = Job(
            organization_id=actor.org_id,
            project_id=project_id,
            job_type=job_type,
            state=JobState.QUEUED.value,
            current_stage="queued",
            idempotency_key=idempotency_key,
            payload_json=json.dumps(safe_payload, default=str),
            created_by=actor.user_id,
        )
        session.add(job)
        session.flush()
        self._emit_event(session, job.id, stage="queued", state=StageState.PASSED.value, summary=f"Job '{job_type}' queued.")
        session.commit()

        if runtime_secrets:
            with self._lock:
                self._runtime_secrets[job.id] = dict(runtime_secrets)

        metrics.inc(f"jobs.enqueued.{job_type}")
        if run_async:
            self.executor.submit(self._execute_job_safe, job.id, actor)
        else:
            self._execute_job_safe(job.id, actor)
            session.refresh(job)
        return job

    def process_pending_jobs(self, limit: int = 20) -> int:
        """Claims and executes queued jobs stored in SQLite (used by `autoswe worker`)."""
        with get_session(self.database_url) as session:
            queued = list(
                session.scalars(
                    select(Job).where(Job.state == JobState.QUEUED.value).order_by(Job.created_at.asc()).limit(limit)
                ).all()
            )
            jobs_to_run = [(j.id, j.created_by, j.organization_id) for j in queued]

        processed = 0
        for job_id, created_by, org_id in jobs_to_run:
            actor = Actor(user_id=created_by, org_id=org_id, role="admin")
            self._execute_job_safe(job_id, actor)
            processed += 1
        return processed

    def run_worker_loop(self, poll_interval: float = 2.0, once: bool = False) -> int:
        """Runs a durable polling worker loop until interrupted (or single pass when once=True)."""
        total = 0
        while True:
            total += self.process_pending_jobs()
            if once:
                return total
            time.sleep(max(0.2, poll_interval))

    def cancel_job(self, session: Session, actor: Actor, job_id: str) -> Job:
        job = session.get(Job, job_id)
        if not job or job.organization_id != actor.org_id:
            raise NotFoundError(f"Job not found: {job_id}")
        cur = JobState(job.state)
        if cur in {JobState.SUCCEEDED, JobState.FAILED, JobState.CANCELLED, JobState.TIMED_OUT}:
            raise ConflictError(f"Job '{job_id}' is already in terminal state '{cur.value}'.")

        self._get_cancel_flag(job_id).set()
        if can_transition_job(cur, JobState.CANCELLED):
            job.state = JobState.CANCELLED.value
            job.current_stage = "cancelled"
            job.finished_at = _utcnow()
            self._emit_event(session, job.id, stage="cancelled", state=StageState.FAILED.value, summary="Job cancelled by user.")
            session.flush()
        return job

    def _emit_event(
        self,
        session: Session,
        job_id: str,
        stage: str,
        state: str,
        summary: str,
        artifact_ids: Optional[List[str]] = None,
    ) -> None:
        existing_count = len(session.scalars(select(JobEvent.id).where(JobEvent.job_id == job_id)).all())
        evt = JobEvent(
            job_id=job_id,
            sequence=existing_count + 1,
            stage=stage,
            state=state,
            summary=summary,
            artifact_ids_json=json.dumps(artifact_ids or []),
        )
        session.add(evt)
        session.flush()

    def _execute_job_safe(self, job_id: str, actor: Actor) -> None:
        with request_context(request_id=actor.request_id, job_id=job_id):
            start_t = time.time()
            try:
                with get_session(self.database_url) as session:
                    job = session.get(Job, job_id)
                    if not job or job.state == JobState.CANCELLED.value:
                        return
                    job.state = JobState.RUNNING.value
                    job.started_at = _utcnow()
                    job.current_stage = "running"

                    attempt_num = len(session.scalars(select(JobAttempt.id).where(JobAttempt.job_id == job.id)).all()) + 1
                    attempt = JobAttempt(job_id=job.id, attempt_number=attempt_num, state=JobState.RUNNING.value)
                    session.add(attempt)
                    session.flush()
                    attempt_id = attempt.id
                    job_type = job.job_type
                    project_id = job.project_id
                    payload = json.loads(job.payload_json)
                    session.commit()

                result_data = self._dispatch(job_id, attempt_id, actor, job_type, project_id, payload)

                with get_session(self.database_url) as session:
                    job = session.get(Job, job_id)
                    attempt = session.get(JobAttempt, attempt_id)
                    if job and job.state != JobState.CANCELLED.value:
                        job.state = JobState.SUCCEEDED.value
                        job.current_stage = "completed"
                        job.result_json = json.dumps(result_data, default=str)
                        job.finished_at = _utcnow()
                        if attempt:
                            attempt.state = JobState.SUCCEEDED.value
                            attempt.finished_at = _utcnow()
                        self._emit_event(session, job.id, stage="completed", state=StageState.PASSED.value, summary=f"Job '{job_type}' completed.")
                        metrics.inc(f"jobs.succeeded.{job_type}")
                        metrics.observe(f"jobs.duration.{job_type}", time.time() - start_t)
            except Exception as exc:
                logger.exception("Background job failed", extra={"extra_fields": {"job_id": job_id}})
                error_code = getattr(exc, "code", "INTERNAL_ERROR")
                with get_session(self.database_url) as session:
                    job = session.get(Job, job_id)
                    if job and job.state != JobState.CANCELLED.value:
                        job.state = JobState.FAILED.value
                        job.current_stage = "failed"
                        job.error_code = error_code
                        job.error_message = str(exc)
                        job.finished_at = _utcnow()
                        self._emit_event(session, job.id, stage="failed", state=StageState.FAILED.value, summary=f"Job failed ({error_code}): {exc}")
                        metrics.inc(f"jobs.failed.{job.job_type}")

    def _record_stage(
        self,
        session: Session,
        job_id: str,
        attempt_id: str,
        stage: str,
        state: str,
        summary: str,
        duration_ms: int = 0,
        exit_code: Optional[int] = 0,
        artifact_ids: Optional[List[str]] = None,
    ) -> None:
        session.add(
            JobStageRun(
                attempt_id=attempt_id,
                stage=stage,
                state=state,
                exit_code=exit_code,
                duration_ms=duration_ms,
                log_artifact_id=artifact_ids[0] if artifact_ids else None,
            )
        )
        job = session.get(Job, job_id)
        if job:
            job.current_stage = stage
        self._emit_event(session, job_id, stage=stage, state=state, summary=summary, artifact_ids=artifact_ids)
        session.flush()

    def _check_cancelled(self, job_id: str) -> None:
        if self._get_cancel_flag(job_id).is_set():
            raise InvalidRequestError("Job cancelled.", code="JOB_CANCELLED")

    def _dispatch(
        self,
        job_id: str,
        attempt_id: str,
        actor: Actor,
        job_type: str,
        project_id: Optional[str],
        payload: Dict[str, Any],
    ) -> Dict[str, Any]:
        if job_type == "resolve_revision":
            with get_session(self.database_url) as session:
                svc = AutoSWEService(session, self.artifact_store)
                rev = svc.resolve_revision(actor, project_id or "", revision=payload.get("revision"))
                self._record_stage(session, job_id, attempt_id, "fetch_revision", StageState.PASSED.value, f"Pinned commit {rev.commit_sha[:12]} (tree {rev.tree_digest[:12]}).")
                return {
                    "revision_id": rev.id,
                    "commit_sha": rev.commit_sha,
                    "tree_digest": rev.tree_digest,
                    "file_count": rev.file_count,
                    "byte_size": rev.byte_size,
                    "license_status": rev.license_status,
                }

        if job_type == "detect_environment":
            with get_session(self.database_url) as session:
                svc = AutoSWEService(session, self.artifact_store)
                prof = svc.detect_environment(
                    actor,
                    project_id or "",
                    revision_id=payload.get("revision_id"),
                    confirm=bool(payload.get("confirm", False)),
                    test_command=payload.get("test_command"),
                )
                self._record_stage(session, job_id, attempt_id, "detect_environment", StageState.PASSED.value, f"Detected Python {prof.runtime_version} (confidence {prof.confidence}).")
                return {
                    "environment_profile_id": prof.id,
                    "revision_id": prof.revision_id,
                    "runtime_version": prof.runtime_version,
                    "confidence": prof.confidence,
                    "test_command": json.loads(prof.test_command_json),
                    "confirmed": bool(prof.confirmed_at),
                }

        if job_type == "generate_tasks":
            return self._run_generate_tasks(job_id, attempt_id, actor, project_id or "", payload)

        if job_type == "validate_task_version":
            return self._run_validate_task_version(job_id, attempt_id, actor, payload["task_version_id"])

        if job_type == "run_evaluation":
            return self._run_evaluation(job_id, attempt_id, actor, payload)

        raise InvalidRequestError(f"Unknown job type: {job_type}")

    def _run_generate_tasks(
        self,
        job_id: str,
        attempt_id: str,
        actor: Actor,
        project_id: str,
        payload: Dict[str, Any],
    ) -> Dict[str, Any]:
        with get_session(self.database_url) as session:
            svc = AutoSWEService(session, self.artifact_store)
            revision_id = payload.get("revision_id")
            if not revision_id:
                rev = svc.resolve_revision(actor, project_id)
                revision_id = rev.id
            else:
                rev = session.get(RepositoryRevision, revision_id)
                if not rev or rev.project_id != project_id:
                    raise NotFoundError(f"Revision not found: {revision_id}")
            env_id = payload.get("environment_profile_id")
            if not env_id:
                env_prof = svc.detect_environment(actor, project_id, revision_id=revision_id, confirm=True)
                env_id = env_prof.id
            snapshot_path = rev.snapshot_path
            self._record_stage(session, job_id, attempt_id, "scan_ast", StageState.RUNNING.value, "Scanning repository AST statically.")

        self._check_cancelled(job_id)
        symbols = ASTScanner(snapshot_path).scan()
        if not symbols:
            raise InvalidRequestError("No viable Python symbols discovered in repository.")

        requested_symbols = payload.get("target_symbols") or []
        if requested_symbols:
            filtered = [s for s in symbols if s.name in requested_symbols or f"{s.file_path}:{s.name}" in requested_symbols]
            if filtered:
                symbols = filtered

        count = max(1, min(int(payload.get("count", 1)), 4))
        archetype_str = payload.get("archetype")
        archetypes = (
            [TaskArchetype(archetype_str)] * count
            if archetype_str
            else [
                TaskArchetype.FEATURE_ADDITION,
                TaskArchetype.EDGE_CASE_BUG_FIX,
                TaskArchetype.DATA_VALIDATION,
                TaskArchetype.PERF_OPTIMIZATION,
            ][:count]
        )

        with self._lock:
            runtime_secrets = self._runtime_secrets.pop(job_id, {})

        provider = (payload.get("provider") or "gemini").lower().strip()
        if provider == "deterministic":
            provider = "gemini" if runtime_secrets.get("llm_api_key") else "deterministic"

        synthesizer = TaskSynthesizer(
            snapshot_path,
            api_key=runtime_secrets.get("llm_api_key"),
            model=payload.get("model", config.model_name),
            provider=provider,
        )
        verifier = MatrixVerifier(snapshot_path, timeout_sec=config.timeout_seconds, prefer_docker=config.prefer_docker)
        mode = payload.get("generation_mode", "deterministic")

        created_tasks: List[Dict[str, Any]] = []
        target_classes = [s for s in symbols if s.symbol_type == "class"] or symbols

        for idx, arch in enumerate(archetypes):
            self._check_cancelled(job_id)
            sym = target_classes[idx % len(target_classes)]
            if mode == "bug_injection":
                cats = [BugCategory.BOUNDARY_CONDITION, BugCategory.NONE_OMISSION, BugCategory.OFF_BY_ONE]
                req, sol = synthesizer.generate_bug_task(sym, cats[idx % len(cats)])
                gen_name = "BugInjectionEngine"
            elif mode == "llm" and synthesizer.gemini_synthesizer.is_api_available():
                req, sol, _, _ = synthesizer.generate_llm_task(sym, arch)
                gen_name = f"LLMTaskSynthesizer:{provider}"
            else:
                req, sol = synthesizer.generate_task(sym, arch)
                gen_name = "UniversalASTMutator"

            with get_session(self.database_url) as session:
                svc = AutoSWEService(session, self.artifact_store)
                task, tv = svc.create_task_candidate(
                    actor=actor,
                    project_id=project_id,
                    revision_id=revision_id,
                    environment_profile_id=env_id,
                    req=req,
                    sol=sol,
                    generator_name=gen_name,
                )
                task_id = task.id
                tv_id = tv.id
                self._record_stage(session, job_id, attempt_id, "generate", StageState.PASSED.value, f"Generated candidate {task_id} (v1) for {sym.name}.")

            self._check_cancelled(job_id)
            t0 = time.time()
            report = verifier.verify_task(req, sol)
            dur_ms = int((time.time() - t0) * 1000)

            with get_session(self.database_url) as session:
                svc = AutoSWEService(session, self.artifact_store)
                summary = svc.record_validation_result(actor, tv_id, report)
                self._record_stage(
                    session,
                    job_id,
                    attempt_id,
                    "verify_matrix",
                    StageState.PASSED.value if report.is_valid else StageState.FAILED.value,
                    report.verdict_summary,
                    duration_ms=dur_ms,
                    exit_code=0 if report.is_valid else 1,
                    artifact_ids=[summary.evidence_artifact_id] if summary.evidence_artifact_id else None,
                )
                created_tasks.append({
                    "task_id": task_id,
                    "task_version_id": tv_id,
                    "version": 1,
                    "archetype": arch.value,
                    "is_valid": report.is_valid,
                    "failure_category": report.failure_category.value,
                })

        return {"tasks": created_tasks, "generated_count": len(created_tasks)}

    def _run_validate_task_version(self, job_id: str, attempt_id: str, actor: Actor, task_version_id: str) -> Dict[str, Any]:
        with get_session(self.database_url) as session:
            svc = AutoSWEService(session, self.artifact_store)
            tv = session.get(TaskVersion, task_version_id)
            if not tv:
                raise NotFoundError(f"TaskVersion not found: {task_version_id}")
            task = session.get(Task, tv.task_id)
            if not task or task.organization_id != actor.org_id:
                raise NotFoundError(f"TaskVersion not found: {task_version_id}")
            rev = session.get(RepositoryRevision, tv.revision_id)
            if not rev:
                raise NotFoundError("Revision missing")

            tv.lifecycle_state = TaskLifecycleState.VALIDATING.value
            task.lifecycle_state = TaskLifecycleState.VALIDATING.value
            instruction_md = svc.read_artifact_text(actor, tv.spec_artifact_id)
            test_code = svc.read_artifact_text(actor, tv.tests_artifact_id)
            patch_diff = svc.read_artifact_text(actor, tv.solution_artifact_id)
            req = TaskRequirement(
                task_id=task.id,
                title=task.title,
                archetype=TaskArchetype(tv.archetype),
                target_file=tv.target_file,
                target_symbol=tv.target_symbol,
                instruction_md=instruction_md,
                acceptance_criteria=json.loads(tv.acceptance_criteria_json),
            )
            target_abs = Path(rev.snapshot_path) / tv.target_file
            orig_content = target_abs.read_text(encoding="utf-8") if target_abs.exists() else ""
            # Apply patch in temp way using patch_diff directly by marking multi/patch path
            sol = TaskSolution(
                task_id=task.id,
                patch_diff=patch_diff,
                modified_content=orig_content,
                test_file_path=tv.test_file_path,
                test_code=test_code,
            )
            snapshot_path = rev.snapshot_path

        # Force MatrixVerifier to apply unified diff cleanly when re-validating stored TaskVersion
        req_for_diff = req.model_copy(update={"target_file": f"{req.target_file}+{req.target_file}"}) if "+" not in req.target_file else req
        t0 = time.time()
        verifier = MatrixVerifier(snapshot_path, timeout_sec=config.timeout_seconds, prefer_docker=config.prefer_docker)
        report = verifier.verify_task(req_for_diff, sol)
        dur_ms = int((time.time() - t0) * 1000)

        with get_session(self.database_url) as session:
            svc = AutoSWEService(session, self.artifact_store)
            summary = svc.record_validation_result(actor, task_version_id, report)
            self._record_stage(
                session,
                job_id,
                attempt_id,
                "validate_matrix",
                StageState.PASSED.value if report.is_valid else StageState.FAILED.value,
                report.verdict_summary,
                duration_ms=dur_ms,
                artifact_ids=[summary.evidence_artifact_id] if summary.evidence_artifact_id else None,
            )
            return {
                "task_version_id": task_version_id,
                "status": summary.status,
                "failure_category": summary.failure_category,
                "is_valid": report.is_valid,
            }

    def _run_evaluation(self, job_id: str, attempt_id: str, actor: Actor, payload: Dict[str, Any]) -> Dict[str, Any]:
        eval_id = payload["evaluation_run_id"]
        task_version_id = payload["task_version_id"]
        candidate_patch_diff = payload["candidate_patch_diff"]
        scoring_policy = payload.get("scoring_policy", "tests_v1")

        # Worker role strictly does NOT read reference solution!
        eval_actor = Actor(user_id=actor.user_id, org_id=actor.org_id, role="eval_worker", request_id=actor.request_id)

        with get_session(self.database_url) as session:
            svc = AutoSWEService(session, self.artifact_store)
            tv = session.get(TaskVersion, task_version_id)
            if not tv:
                raise NotFoundError(f"TaskVersion not found: {task_version_id}")
            task = session.get(Task, tv.task_id)
            if not task or task.organization_id != actor.org_id:
                raise NotFoundError(f"TaskVersion not found: {task_version_id}")
            rev = session.get(RepositoryRevision, tv.revision_id)
            if not rev:
                raise NotFoundError("Revision missing")

            eval_run = session.get(EvaluationRun, eval_id)
            if eval_run:
                eval_run.state = JobState.RUNNING.value

            test_code = svc.read_artifact_text(eval_actor, tv.tests_artifact_id)
            test_file_path = tv.test_file_path
            snapshot_path = rev.snapshot_path
            project_id = task.project_id

        runner = EvaluationRunner(prefer_docker=config.prefer_docker, timeout_sec=config.timeout_seconds)
        outcome = runner.evaluate_submission(
            snapshot_dir=snapshot_path,
            test_file_path=test_file_path,
            test_code=test_code,
            candidate_patch_diff=candidate_patch_diff,
            scoring_policy=scoring_policy,
        )

        with get_session(self.database_url) as session:
            svc = AutoSWEService(session, self.artifact_store)
            sub_art = svc._store_artifact(actor, project_id, candidate_patch_diff, ArtifactClassification.EVALUATION_SUBMISSION, "text/x-diff")
            ev_json = json.dumps({
                "passed": outcome.passed,
                "result": outcome.result,
                "failure_category": outcome.failure_category.value,
                "score": outcome.score,
                "duration_sec": outcome.duration_sec,
                "exit_code": outcome.exit_code,
                "sandboxed_by": outcome.sandboxed_by,
                "stdout": outcome.stdout,
                "stderr": outcome.stderr,
            }, indent=2)
            ev_art = svc._store_artifact(actor, project_id, ev_json, ArtifactClassification.VALIDATION_LOG, "application/json")

            case = EvaluationCase(
                evaluation_run_id=eval_id,
                submission_artifact_id=sub_art.id,
                result=outcome.result,
                failure_category=outcome.failure_category.value,
                score_json=json.dumps({"score": outcome.score, "duration_sec": outcome.duration_sec, "exit_code": outcome.exit_code}),
                evidence_artifact_id=ev_art.id,
            )
            session.add(case)
            eval_run = session.get(EvaluationRun, eval_id)
            if eval_run:
                eval_run.state = JobState.SUCCEEDED.value
                eval_run.finished_at = _utcnow()

            self._record_stage(
                session,
                job_id,
                attempt_id,
                "evaluate_submission",
                StageState.PASSED.value if outcome.passed else StageState.FAILED.value,
                f"Evaluation {outcome.result} (score={outcome.score}, category={outcome.failure_category.value}).",
                duration_ms=int(outcome.duration_sec * 1000),
                exit_code=outcome.exit_code,
                artifact_ids=[ev_art.id],
            )
            return {
                "evaluation_run_id": eval_id,
                "passed": outcome.passed,
                "result": outcome.result,
                "score": outcome.score,
                "failure_category": outcome.failure_category.value,
            }
