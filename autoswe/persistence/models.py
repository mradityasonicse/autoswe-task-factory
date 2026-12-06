import datetime
import uuid
from typing import Optional

from sqlalchemy import (
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from .db import Base


def _utcnow() -> datetime.datetime:
    return datetime.datetime.now(datetime.timezone.utc)


def _new_id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:16]}"


class Organization(Base):
    __tablename__ = "organizations"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=lambda: _new_id("org"))
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    created_at: Mapped[datetime.datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)


class Membership(Base):
    __tablename__ = "memberships"
    __table_args__ = (UniqueConstraint("organization_id", "user_id", name="uq_org_user"),)

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=lambda: _new_id("mem"))
    organization_id: Mapped[str] = mapped_column(ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False)
    user_id: Mapped[str] = mapped_column(String(64), nullable=False)
    role: Mapped[str] = mapped_column(String(32), nullable=False, default="member")
    created_at: Mapped[datetime.datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)


class Project(Base):
    __tablename__ = "projects"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=lambda: _new_id("prj"))
    organization_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    source_type: Mapped[str] = mapped_column(String(32), nullable=False)  # local | git | zip
    source_locator: Mapped[str] = mapped_column(Text, nullable=False)
    retention_days: Mapped[int] = mapped_column(Integer, nullable=False, default=30)
    created_by: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[datetime.datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)
    deleted_at: Mapped[Optional[datetime.datetime]] = mapped_column(DateTime(timezone=True), nullable=True)


class RepositoryRevision(Base):
    __tablename__ = "repository_revisions"
    __table_args__ = (UniqueConstraint("project_id", "commit_sha", "tree_digest", name="uq_proj_rev_digest"),)

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=lambda: _new_id("rev"))
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True)
    commit_sha: Mapped[str] = mapped_column(String(128), nullable=False)
    tree_digest: Mapped[str] = mapped_column(String(64), nullable=False)
    snapshot_path: Mapped[str] = mapped_column(Text, nullable=False)
    file_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    byte_size: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    license_status: Mapped[str] = mapped_column(String(64), nullable=False, default="UNKNOWN")
    fetched_at: Mapped[datetime.datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)


class EnvironmentProfile(Base):
    __tablename__ = "environment_profiles"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=lambda: _new_id("env"))
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True)
    revision_id: Mapped[str] = mapped_column(ForeignKey("repository_revisions.id", ondelete="CASCADE"), nullable=False)
    runtime_name: Mapped[str] = mapped_column(String(32), nullable=False, default="python")
    runtime_version: Mapped[str] = mapped_column(String(64), nullable=False, default="3.11")
    manifests_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    install_spec_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    test_command_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    confidence: Mapped[float] = mapped_column(Float, nullable=False, default=0.5)
    supported: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    unsupported_reasons_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    confirmed_by: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    confirmed_at: Mapped[Optional[datetime.datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    config_digest: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[datetime.datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)


class Job(Base):
    __tablename__ = "jobs"
    __table_args__ = (
        UniqueConstraint("organization_id", "job_type", "idempotency_key", name="uq_job_idempotency"),
        Index("ix_jobs_org_state_created", "organization_id", "state", "created_at"),
    )

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=lambda: _new_id("job"))
    organization_id: Mapped[str] = mapped_column(String(64), nullable=False)
    project_id: Mapped[Optional[str]] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), nullable=True)
    job_type: Mapped[str] = mapped_column(String(64), nullable=False)
    state: Mapped[str] = mapped_column(String(32), nullable=False, default="queued")
    current_stage: Mapped[str] = mapped_column(String(64), nullable=False, default="queued")
    idempotency_key: Mapped[Optional[str]] = mapped_column(String(128), nullable=True)
    payload_json: Mapped[str] = mapped_column(Text, nullable=False, default="{}")
    result_json: Mapped[str] = mapped_column(Text, nullable=False, default="{}")
    error_code: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    error_message: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_by: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[datetime.datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)
    started_at: Mapped[Optional[datetime.datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    finished_at: Mapped[Optional[datetime.datetime]] = mapped_column(DateTime(timezone=True), nullable=True)


class JobAttempt(Base):
    __tablename__ = "job_attempts"
    __table_args__ = (UniqueConstraint("job_id", "attempt_number", name="uq_job_attempt"),)

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=lambda: _new_id("att"))
    job_id: Mapped[str] = mapped_column(ForeignKey("jobs.id", ondelete="CASCADE"), nullable=False, index=True)
    attempt_number: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    worker_id: Mapped[str] = mapped_column(String(64), nullable=False, default="local-worker")
    state: Mapped[str] = mapped_column(String(32), nullable=False, default="running")
    started_at: Mapped[datetime.datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)
    finished_at: Mapped[Optional[datetime.datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    error_code: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)


class JobStageRun(Base):
    __tablename__ = "job_stage_runs"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=lambda: _new_id("stg"))
    attempt_id: Mapped[str] = mapped_column(ForeignKey("job_attempts.id", ondelete="CASCADE"), nullable=False, index=True)
    stage: Mapped[str] = mapped_column(String(64), nullable=False)
    state: Mapped[str] = mapped_column(String(32), nullable=False, default="running")
    exit_code: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    duration_ms: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    log_artifact_id: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime.datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)


class JobEvent(Base):
    __tablename__ = "job_events"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=lambda: _new_id("evt"))
    job_id: Mapped[str] = mapped_column(ForeignKey("jobs.id", ondelete="CASCADE"), nullable=False, index=True)
    sequence: Mapped[int] = mapped_column(Integer, nullable=False)
    stage: Mapped[str] = mapped_column(String(64), nullable=False)
    state: Mapped[str] = mapped_column(String(32), nullable=False)
    summary: Mapped[str] = mapped_column(Text, nullable=False)
    artifact_ids_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    occurred_at: Mapped[datetime.datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)


class ArtifactRecord(Base):
    __tablename__ = "artifacts"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=lambda: _new_id("art"))
    organization_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    project_id: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    object_key: Mapped[str] = mapped_column(Text, nullable=False)
    sha256: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    media_type: Mapped[str] = mapped_column(String(64), nullable=False)
    byte_size: Mapped[int] = mapped_column(Integer, nullable=False)
    classification: Mapped[str] = mapped_column(String(64), nullable=False)
    retention_until: Mapped[Optional[datetime.datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime.datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)


class Task(Base):
    __tablename__ = "tasks"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=lambda: _new_id("tsk"))
    organization_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True)
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    lifecycle_state: Mapped[str] = mapped_column(String(32), nullable=False, default="candidate")
    current_version_id: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    created_by: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[datetime.datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)


class TaskVersion(Base):
    __tablename__ = "task_versions"
    __table_args__ = (UniqueConstraint("task_id", "version_number", name="uq_task_version_num"),)

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=lambda: _new_id("tv"))
    task_id: Mapped[str] = mapped_column(ForeignKey("tasks.id", ondelete="CASCADE"), nullable=False, index=True)
    version_number: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    revision_id: Mapped[str] = mapped_column(ForeignKey("repository_revisions.id", ondelete="CASCADE"), nullable=False)
    environment_profile_id: Mapped[Optional[str]] = mapped_column(ForeignKey("environment_profiles.id", ondelete="SET NULL"), nullable=True)
    archetype: Mapped[str] = mapped_column(String(64), nullable=False)
    target_file: Mapped[str] = mapped_column(String(400), nullable=False)
    target_symbol: Mapped[str] = mapped_column(String(200), nullable=False)
    test_file_path: Mapped[str] = mapped_column(String(400), nullable=False)
    acceptance_criteria_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    spec_artifact_id: Mapped[str] = mapped_column(ForeignKey("artifacts.id"), nullable=False)
    tests_artifact_id: Mapped[str] = mapped_column(ForeignKey("artifacts.id"), nullable=False)
    solution_artifact_id: Mapped[str] = mapped_column(ForeignKey("artifacts.id"), nullable=False)
    generator_name: Mapped[str] = mapped_column(String(64), nullable=False, default="UniversalASTMutator")
    generator_version: Mapped[str] = mapped_column(String(32), nullable=False, default="1.0.0")
    prompt_version: Mapped[str] = mapped_column(String(32), nullable=False, default="v1")
    seed: Mapped[int] = mapped_column(Integer, nullable=False, default=42)
    input_digest: Mapped[str] = mapped_column(String(64), nullable=False)
    lifecycle_state: Mapped[str] = mapped_column(String(32), nullable=False, default="candidate")
    created_at: Mapped[datetime.datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)


class TaskValidationSummary(Base):
    __tablename__ = "task_validation_summaries"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=lambda: _new_id("val"))
    task_version_id: Mapped[str] = mapped_column(ForeignKey("task_versions.id", ondelete="CASCADE"), nullable=False, index=True)
    policy_version: Mapped[str] = mapped_column(String(32), nullable=False, default="clint_v1")
    status: Mapped[str] = mapped_column(String(32), nullable=False)  # valid | rejected
    failure_category: Mapped[str] = mapped_column(String(64), nullable=False, default="NONE")
    evidence_artifact_id: Mapped[Optional[str]] = mapped_column(ForeignKey("artifacts.id"), nullable=True)
    report_json: Mapped[str] = mapped_column(Text, nullable=False)
    completed_at: Mapped[datetime.datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)


class TaskReview(Base):
    __tablename__ = "task_reviews"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=lambda: _new_id("revw"))
    task_version_id: Mapped[str] = mapped_column(ForeignKey("task_versions.id", ondelete="CASCADE"), nullable=False, index=True)
    reviewer_id: Mapped[str] = mapped_column(String(64), nullable=False)
    decision: Mapped[str] = mapped_column(String(32), nullable=False)  # approve | reject
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime.datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)


class EvaluationRun(Base):
    __tablename__ = "evaluation_runs"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=lambda: _new_id("eval"))
    organization_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    task_version_id: Mapped[str] = mapped_column(ForeignKey("task_versions.id", ondelete="CASCADE"), nullable=False, index=True)
    agent_name: Mapped[str] = mapped_column(String(128), nullable=False)
    agent_version: Mapped[str] = mapped_column(String(64), nullable=False, default="1.0")
    scoring_policy: Mapped[str] = mapped_column(String(64), nullable=False, default="tests_v1")
    state: Mapped[str] = mapped_column(String(32), nullable=False, default="queued")
    config_digest: Mapped[str] = mapped_column(String(64), nullable=False)
    created_by: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[datetime.datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)
    finished_at: Mapped[Optional[datetime.datetime]] = mapped_column(DateTime(timezone=True), nullable=True)


class EvaluationCase(Base):
    __tablename__ = "evaluation_cases"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=lambda: _new_id("ecase"))
    evaluation_run_id: Mapped[str] = mapped_column(ForeignKey("evaluation_runs.id", ondelete="CASCADE"), nullable=False, index=True)
    submission_artifact_id: Mapped[str] = mapped_column(ForeignKey("artifacts.id"), nullable=False)
    result: Mapped[str] = mapped_column(String(32), nullable=False)  # passed | failed | error
    failure_category: Mapped[str] = mapped_column(String(64), nullable=False, default="NONE")
    score_json: Mapped[str] = mapped_column(Text, nullable=False, default="{}")
    evidence_artifact_id: Mapped[Optional[str]] = mapped_column(ForeignKey("artifacts.id"), nullable=True)
    created_at: Mapped[datetime.datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)


class AuditEvent(Base):
    __tablename__ = "audit_events"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=lambda: _new_id("aud"))
    organization_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    actor_type: Mapped[str] = mapped_column(String(32), nullable=False, default="user")
    actor_id: Mapped[str] = mapped_column(String(64), nullable=False)
    action: Mapped[str] = mapped_column(String(128), nullable=False)
    target_type: Mapped[str] = mapped_column(String(64), nullable=False)
    target_id: Mapped[str] = mapped_column(String(64), nullable=False)
    request_id: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    metadata_json: Mapped[str] = mapped_column(Text, nullable=False, default="{}")
    created_at: Mapped[datetime.datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)
