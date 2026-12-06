import datetime
import hashlib
import json
import shutil
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..artifacts import ArtifactClassification, ContentAddressedArtifactStore
from ..config import config
from ..env_detector import EnvironmentDetector
from ..harbor import HarborPackager
from ..models import FailureCategory, TaskArchetype, TaskRequirement, TaskSolution, ValidationMatrixReport
from ..observability import get_logger
from ..patcher import CodePatcher, validate_patch_paths
from ..quality_gates import ThreeGateEvaluator
from ..persistence import (
    ArtifactRecord,
    AuditEvent,
    EnvironmentProfile,
    EvaluationCase,
    EvaluationRun,
    Job,
    JobAttempt,
    JobEvent,
    JobStageRun,
    Organization,
    Project,
    RepositoryRevision,
    Task,
    TaskReview,
    TaskValidationSummary,
    TaskVersion,
)
from ..repo_resolver import RepositoryResolver, redact_locator
from .errors import ConflictError, ForbiddenError, InvalidRequestError, NotFoundError, UnsupportedRuntimeError
from .state import JobState, TaskLifecycleState, can_transition_job, can_transition_task

logger = get_logger("core.service")


@dataclass(frozen=True)
class Actor:
    user_id: str
    org_id: str
    role: str  # "member" | "reviewer" | "admin" | "eval_worker"
    request_id: Optional[str] = None


def _utcnow() -> datetime.datetime:
    return datetime.datetime.now(datetime.timezone.utc)


def _sha256_json(obj: Any) -> str:
    return hashlib.sha256(json.dumps(obj, sort_keys=True, default=str).encode("utf-8")).hexdigest()


class AutoSWEService:
    """Domain & persistence service layer independent of FastAPI and queue workers."""

    def __init__(
        self,
        session: Session,
        artifact_store: Optional[ContentAddressedArtifactStore] = None,
        workspaces_dir: Optional[str | Path] = None,
    ):
        self.session = session
        self.artifact_store = artifact_store or ContentAddressedArtifactStore(config.data_dir / "artifacts")
        self.workspaces_dir = Path(workspaces_dir or config.workspaces_dir).resolve()
        self.resolver = RepositoryResolver(str(self.workspaces_dir))

    # ------------------------------------------------------------------
    # Authorization & Audit
    # ------------------------------------------------------------------
    @staticmethod
    def assert_role(actor: Actor, allowed_roles: set[str], action: str = "perform action") -> None:
        if actor.role not in allowed_roles:
            raise ForbiddenError(f"Role '{actor.role}' is not authorized to {action}.")

    def ensure_org(self, org_id: str) -> None:
        if not self.session.get(Organization, org_id):
            self.session.add(Organization(id=org_id, name=org_id))
            self.session.flush()

    def record_audit(
        self,
        actor: Actor,
        action: str,
        target_type: str,
        target_id: str,
        metadata: Optional[Dict[str, Any]] = None,
    ) -> AuditEvent:
        evt = AuditEvent(
            organization_id=actor.org_id,
            actor_type="user",
            actor_id=actor.user_id,
            action=action,
            target_type=target_type,
            target_id=target_id,
            request_id=actor.request_id,
            metadata_json=json.dumps(metadata or {}, default=str),
        )
        self.session.add(evt)
        self.session.flush()
        return evt

    def _store_artifact(
        self,
        actor: Actor,
        project_id: Optional[str],
        content: str | bytes,
        classification: ArtifactClassification,
        media_type: str = "text/plain",
        retention_days: int = 30,
    ) -> ArtifactRecord:
        raw = content.encode("utf-8") if isinstance(content, str) else content
        stored = self.artifact_store.put_bytes(
            raw,
            classification=classification,
            media_type=media_type,
            org_id=actor.org_id,
            project_id=project_id or "global",
        )
        rec = ArtifactRecord(
            organization_id=actor.org_id,
            project_id=project_id,
            object_key=stored.object_key,
            sha256=stored.sha256,
            media_type=stored.media_type,
            byte_size=stored.byte_size,
            classification=classification.value,
            retention_until=_utcnow() + datetime.timedelta(days=retention_days),
        )
        self.session.add(rec)
        self.session.flush()
        return rec

    def read_artifact_text(self, actor: Actor, artifact_id: str) -> str:
        rec = self.session.get(ArtifactRecord, artifact_id)
        if not rec or rec.organization_id != actor.org_id:
            raise NotFoundError(f"Artifact not found: {artifact_id}")
        cls = ArtifactClassification(rec.classification)
        try:
            return self.artifact_store.get_text(rec.sha256, classification=cls, role=actor.role)
        except PermissionError as exc:
            raise ForbiddenError(str(exc)) from exc

    # ------------------------------------------------------------------
    # Projects, Revisions & Environments
    # ------------------------------------------------------------------
    def create_project(
        self,
        actor: Actor,
        name: str,
        source_type: str,
        source_locator: str,
        retention_days: int = 30,
    ) -> Project:
        self.assert_role(actor, {"member", "reviewer", "admin"}, "create project")
        if source_type not in {"local", "git", "zip"}:
            raise InvalidRequestError(f"Unsupported source_type: {source_type}")
        if not name.strip() or not source_locator.strip():
            raise InvalidRequestError("Project name and source_locator are required.")
        raw_loc = source_locator.strip()
        lower_loc = raw_loc.lower()
        if lower_loc.startswith(("file://", "ftp://", "javascript:", "data:")):
            raise InvalidRequestError("Unsupported or unsafe source_locator URI scheme.")
        if lower_loc.startswith(("https://", "git@")):
            source_type = "git"
        elif lower_loc.endswith(".zip") and source_type == "local":
            source_type = "zip"
        if source_type == "git" and not (lower_loc.startswith("https://") or lower_loc.startswith("git@")):
            raise InvalidRequestError("Git source_locator must use https:// or git@ SSH URL.")
        self.ensure_org(actor.org_id)

        proj = Project(
            organization_id=actor.org_id,
            name=name.strip(),
            source_type=source_type,
            source_locator=redact_locator(source_locator),
            retention_days=max(1, retention_days),
            created_by=actor.user_id,
        )
        self.session.add(proj)
        self.session.flush()
        self.record_audit(actor, "project.created", "project", proj.id, {"name": proj.name, "source_type": source_type})
        return proj

    def get_project(self, actor: Actor, project_id: str) -> Project:
        proj = self.session.get(Project, project_id)
        if not proj or proj.deleted_at is not None or proj.organization_id != actor.org_id:
            raise NotFoundError(f"Project not found: {project_id}")
        return proj

    def list_projects(self, actor: Actor) -> List[Project]:
        stmt = (
            select(Project)
            .where(Project.organization_id == actor.org_id, Project.deleted_at.is_(None))
            .order_by(Project.created_at.desc())
        )
        return list(self.session.scalars(stmt).all())

    def soft_delete_project(self, actor: Actor, project_id: str) -> Project:
        self.assert_role(actor, {"admin", "member"}, "delete project")
        proj = self.get_project(actor, project_id)
        proj.deleted_at = _utcnow()
        self.record_audit(actor, "project.deleted", "project", proj.id)
        self.session.flush()
        return proj

    def resolve_revision(self, actor: Actor, project_id: str, revision: Optional[str] = None) -> RepositoryRevision:
        self.assert_role(actor, {"member", "reviewer", "admin"}, "resolve revision")
        proj = self.get_project(actor, project_id)
        resolved = self.resolver.resolve_with_metadata(proj.source_locator, revision=revision)

        stmt = select(RepositoryRevision).where(
            RepositoryRevision.project_id == proj.id,
            RepositoryRevision.commit_sha == resolved.commit_sha,
            RepositoryRevision.tree_digest == resolved.tree_digest,
        )
        existing = self.session.scalar(stmt)
        if existing:
            return existing

        rev = RepositoryRevision(
            project_id=proj.id,
            commit_sha=resolved.commit_sha,
            tree_digest=resolved.tree_digest,
            snapshot_path=str(resolved.snapshot_path),
            file_count=resolved.file_count,
            byte_size=resolved.byte_size,
            license_status=resolved.license_status,
        )
        self.session.add(rev)
        self.session.flush()
        self.record_audit(actor, "revision.resolved", "revision", rev.id, {"commit_sha": rev.commit_sha, "tree_digest": rev.tree_digest})
        return rev

    def detect_environment(
        self,
        actor: Actor,
        project_id: str,
        revision_id: Optional[str] = None,
        confirm: bool = False,
        test_command: Optional[List[str]] = None,
    ) -> EnvironmentProfile:
        self.assert_role(actor, {"member", "reviewer", "admin"}, "detect environment")
        proj = self.get_project(actor, project_id)

        if revision_id:
            rev = self.session.get(RepositoryRevision, revision_id)
            if not rev or rev.project_id != proj.id:
                raise NotFoundError(f"Revision not found: {revision_id}")
        else:
            rev = self.session.scalar(
                select(RepositoryRevision)
                .where(RepositoryRevision.project_id == proj.id)
                .order_by(RepositoryRevision.fetched_at.desc())
            )
            if not rev:
                rev = self.resolve_revision(actor, proj.id)

        info = EnvironmentDetector(rev.snapshot_path).inspect()
        if not info["supported"]:
            raise UnsupportedRuntimeError(
                "Repository does not contain a supported Python project layout.",
                details={"unsupported_reasons": info["unsupported_reasons"]},
            )

        selected_cmd = test_command or info["recommended_test_command"]
        cfg_digest = _sha256_json({
            "revision_id": rev.id,
            "runtime_version": info["runtime_version"],
            "test_command": selected_cmd,
        })

        prof = EnvironmentProfile(
            project_id=proj.id,
            revision_id=rev.id,
            runtime_name=info["runtime_name"],
            runtime_version=info["runtime_version"],
            manifests_json=json.dumps(info["manifests"]),
            install_spec_json=json.dumps([]),
            test_command_json=json.dumps(selected_cmd),
            confidence=float(info["confidence"]),
            supported=1 if info["supported"] else 0,
            unsupported_reasons_json=json.dumps(info["unsupported_reasons"]),
            confirmed_by=actor.user_id if confirm else None,
            confirmed_at=_utcnow() if confirm else None,
            config_digest=cfg_digest,
        )
        self.session.add(prof)
        self.session.flush()
        self.record_audit(actor, "environment.detected", "environment_profile", prof.id, {"confirmed": confirm})
        return prof

    # ------------------------------------------------------------------
    # Tasks, Immutable Versions, Validation & Review
    # ------------------------------------------------------------------
    def create_task_candidate(
        self,
        actor: Actor,
        project_id: str,
        revision_id: str,
        environment_profile_id: Optional[str],
        req: TaskRequirement,
        sol: TaskSolution,
        generator_name: str = "UniversalASTMutator",
        generator_version: str = "1.0.0",
        prompt_version: str = "v1",
        seed: int = 42,
    ) -> tuple[Task, TaskVersion]:
        self.assert_role(actor, {"member", "reviewer", "admin"}, "create task")
        proj = self.get_project(actor, project_id)
        rev = self.session.get(RepositoryRevision, revision_id)
        if not rev or rev.project_id != proj.id:
            raise NotFoundError(f"Revision not found: {revision_id}")

        validate_patch_paths(sol.patch_diff, Path(rev.snapshot_path))

        spec_art = self._store_artifact(actor, proj.id, req.instruction_md, ArtifactClassification.TASK_SPEC, "text/markdown", proj.retention_days)
        tests_art = self._store_artifact(actor, proj.id, sol.test_code, ArtifactClassification.TASK_TESTS, "text/x-python", proj.retention_days)
        sol_art = self._store_artifact(actor, proj.id, sol.patch_diff, ArtifactClassification.REFERENCE_SOLUTION, "text/x-diff", proj.retention_days)

        task = Task(
            organization_id=actor.org_id,
            project_id=proj.id,
            title=req.title,
            lifecycle_state=TaskLifecycleState.CANDIDATE.value,
            created_by=actor.user_id,
        )
        self.session.add(task)
        self.session.flush()

        input_digest = _sha256_json({
            "revision_tree": rev.tree_digest,
            "spec_sha": spec_art.sha256,
            "tests_sha": tests_art.sha256,
            "sol_sha": sol_art.sha256,
            "env_id": environment_profile_id,
        })

        tv = TaskVersion(
            task_id=task.id,
            version_number=1,
            revision_id=rev.id,
            environment_profile_id=environment_profile_id,
            archetype=req.archetype.value,
            target_file=req.target_file,
            target_symbol=req.target_symbol,
            test_file_path=sol.test_file_path,
            acceptance_criteria_json=json.dumps(req.acceptance_criteria),
            spec_artifact_id=spec_art.id,
            tests_artifact_id=tests_art.id,
            solution_artifact_id=sol_art.id,
            generator_name=generator_name,
            generator_version=generator_version,
            prompt_version=prompt_version,
            seed=seed,
            input_digest=input_digest,
            lifecycle_state=TaskLifecycleState.CANDIDATE.value,
        )
        self.session.add(tv)
        self.session.flush()
        task.current_version_id = tv.id
        self.session.flush()
        return task, tv

    def create_new_task_version(
        self,
        actor: Actor,
        task_id: str,
        instruction_md: Optional[str] = None,
        test_code: Optional[str] = None,
        patch_diff: Optional[str] = None,
    ) -> TaskVersion:
        """Creates an immutable new TaskVersion when any content changes, clearing prior validation."""
        self.assert_role(actor, {"member", "reviewer", "admin"}, "edit task")
        task = self.session.get(Task, task_id)
        if not task or task.organization_id != actor.org_id:
            raise NotFoundError(f"Task not found: {task_id}")
        current = self.session.get(TaskVersion, task.current_version_id) if task.current_version_id else None
        if not current:
            raise NotFoundError("Current task version not found")
        rev = self.session.get(RepositoryRevision, current.revision_id)
        proj = self.get_project(actor, task.project_id)

        spec_id = current.spec_artifact_id
        tests_id = current.tests_artifact_id
        sol_id = current.solution_artifact_id

        if instruction_md is not None:
            spec_id = self._store_artifact(actor, proj.id, instruction_md, ArtifactClassification.TASK_SPEC, "text/markdown", proj.retention_days).id
        if test_code is not None:
            tests_id = self._store_artifact(actor, proj.id, test_code, ArtifactClassification.TASK_TESTS, "text/x-python", proj.retention_days).id
        if patch_diff is not None:
            if rev:
                validate_patch_paths(patch_diff, Path(rev.snapshot_path))
            sol_id = self._store_artifact(actor, proj.id, patch_diff, ArtifactClassification.REFERENCE_SOLUTION, "text/x-diff", proj.retention_days).id

        next_num = current.version_number + 1
        new_digest = _sha256_json({
            "revision_tree": rev.tree_digest if rev else "",
            "spec_id": spec_id,
            "tests_id": tests_id,
            "sol_id": sol_id,
            "env_id": current.environment_profile_id,
        })
        tv = TaskVersion(
            task_id=task.id,
            version_number=next_num,
            revision_id=current.revision_id,
            environment_profile_id=current.environment_profile_id,
            archetype=current.archetype,
            target_file=current.target_file,
            target_symbol=current.target_symbol,
            test_file_path=current.test_file_path,
            acceptance_criteria_json=current.acceptance_criteria_json,
            spec_artifact_id=spec_id,
            tests_artifact_id=tests_id,
            solution_artifact_id=sol_id,
            generator_name=current.generator_name,
            generator_version=current.generator_version,
            prompt_version=current.prompt_version,
            seed=current.seed,
            input_digest=new_digest,
            lifecycle_state=TaskLifecycleState.CANDIDATE.value,
        )
        self.session.add(tv)
        self.session.flush()
        task.current_version_id = tv.id
        task.lifecycle_state = TaskLifecycleState.CANDIDATE.value
        self.record_audit(actor, "task_version.created", "task_version", tv.id, {"version": next_num})
        self.session.flush()
        return tv

    def record_validation_result(
        self,
        actor: Actor,
        task_version_id: str,
        report: ValidationMatrixReport,
        policy_version: str = "clint_v1",
    ) -> TaskValidationSummary:
        tv = self.session.get(TaskVersion, task_version_id)
        if not tv:
            raise NotFoundError(f"TaskVersion not found: {task_version_id}")
        task = self.session.get(Task, tv.task_id)
        if not task or task.organization_id != actor.org_id:
            raise NotFoundError(f"Task not found for version: {task_version_id}")

        report_json = json.dumps(report.model_dump(), indent=2)
        log_art = self._store_artifact(actor, task.project_id, report_json, ArtifactClassification.VALIDATION_LOG, "application/json")

        new_state = TaskLifecycleState.NEEDS_REVIEW.value if report.is_valid else TaskLifecycleState.REJECTED.value
        tv.lifecycle_state = new_state
        task.lifecycle_state = new_state

        summary = TaskValidationSummary(
            task_version_id=tv.id,
            policy_version=policy_version,
            status="valid" if report.is_valid else "rejected",
            failure_category=report.failure_category.value,
            evidence_artifact_id=log_art.id,
            report_json=report_json,
        )
        self.session.add(summary)
        self.session.flush()
        self.record_audit(
            actor,
            "task_version.validated",
            "task_version",
            tv.id,
            {"status": summary.status, "failure_category": summary.failure_category},
        )
        return summary

    def review_task_version(
        self,
        actor: Actor,
        task_version_id: str,
        decision: str,
        reason: str,
    ) -> TaskReview:
        self.assert_role(actor, {"reviewer", "admin"}, "review task version")
        if decision not in {"approve", "reject"}:
            raise InvalidRequestError("Review decision must be 'approve' or 'reject'.")
        if not reason.strip():
            raise InvalidRequestError("Review reason is required.")

        tv = self.session.get(TaskVersion, task_version_id)
        if not tv:
            raise NotFoundError(f"TaskVersion not found: {task_version_id}")
        task = self.session.get(Task, tv.task_id)
        if not task or task.organization_id != actor.org_id:
            raise NotFoundError(f"TaskVersion not found: {task_version_id}")

        latest_val = self.session.scalar(
            select(TaskValidationSummary)
            .where(TaskValidationSummary.task_version_id == tv.id)
            .order_by(TaskValidationSummary.completed_at.desc())
        )
        if decision == "approve":
            if not latest_val or latest_val.status != "valid":
                raise ConflictError("Cannot approve a task version without passing validation evidence.")
            target_state = TaskLifecycleState.APPROVED
        else:
            target_state = TaskLifecycleState.REJECTED

        cur_state = TaskLifecycleState(tv.lifecycle_state)
        if not can_transition_task(cur_state, target_state):
            raise ConflictError(f"Invalid task lifecycle transition: {cur_state.value} -> {target_state.value}")

        tv.lifecycle_state = target_state.value
        task.lifecycle_state = target_state.value

        rev = TaskReview(
            task_version_id=tv.id,
            reviewer_id=actor.user_id,
            decision=decision,
            reason=reason.strip(),
        )
        self.session.add(rev)
        self.session.flush()
        self.record_audit(actor, f"task_version.{decision}d", "task_version", tv.id, {"reason": rev.reason})
        return rev

    def get_task_version_view(self, actor: Actor, task_id: str, version: int) -> Dict[str, Any]:
        task = self.session.get(Task, task_id)
        if not task or task.organization_id != actor.org_id:
            raise NotFoundError(f"Task not found: {task_id}")
        tv = self.session.scalar(
            select(TaskVersion).where(TaskVersion.task_id == task_id, TaskVersion.version_number == version)
        )
        if not tv:
            raise NotFoundError(f"Task {task_id} version {version} not found")

        rev = self.session.get(RepositoryRevision, tv.revision_id)
        val = self.session.scalar(
            select(TaskValidationSummary)
            .where(TaskValidationSummary.task_version_id == tv.id)
            .order_by(TaskValidationSummary.completed_at.desc())
        )
        reviews = list(
            self.session.scalars(
                select(TaskReview).where(TaskReview.task_version_id == tv.id).order_by(TaskReview.created_at.desc())
            ).all()
        )

        # Enforce ACL: eval_worker NEVER receives reference solution!
        include_solution = actor.role in {"member", "reviewer", "admin"}
        return {
            "task_id": task.id,
            "task_version_id": tv.id,
            "version": tv.version_number,
            "project_id": task.project_id,
            "title": task.title,
            "archetype": tv.archetype,
            "target_file": tv.target_file,
            "target_symbol": tv.target_symbol,
            "test_file_path": tv.test_file_path,
            "lifecycle_state": tv.lifecycle_state,
            "acceptance_criteria": json.loads(tv.acceptance_criteria_json),
            "base_commit": rev.commit_sha if rev else None,
            "tree_digest": rev.tree_digest if rev else None,
            "instruction_md": self.read_artifact_text(actor, tv.spec_artifact_id),
            "test_code": self.read_artifact_text(actor, tv.tests_artifact_id),
            "reference_patch_diff": self.read_artifact_text(actor, tv.solution_artifact_id) if include_solution else None,
            "provenance": {
                "generator_name": tv.generator_name,
                "generator_version": tv.generator_version,
                "prompt_version": tv.prompt_version,
                "seed": tv.seed,
                "input_digest": tv.input_digest,
            },
            "validation": {
                "status": val.status,
                "failure_category": val.failure_category,
                "policy_version": val.policy_version,
                "report": json.loads(val.report_json),
            } if val else None,
            "reviews": [
                {"id": r.id, "reviewer_id": r.reviewer_id, "decision": r.decision, "reason": r.reason, "created_at": r.created_at.isoformat()}
                for r in reviews
            ],
        }

    def export_task_version(self, actor: Actor, task_version_id: str, include_solution: bool = True) -> Dict[str, Any]:
        self.assert_role(actor, {"member", "reviewer", "admin"}, "export task version")
        tv = self.session.get(TaskVersion, task_version_id)
        if not tv:
            raise NotFoundError(f"TaskVersion not found: {task_version_id}")
        task = self.session.get(Task, tv.task_id)
        if not task or task.organization_id != actor.org_id:
            raise NotFoundError(f"TaskVersion not found: {task_version_id}")

        view = self.get_task_version_view(actor, task.id, tv.version_number)
        if not include_solution:
            view["reference_patch_diff"] = None

        bundle = {
            "schema_version": "swe_bench_v1",
            "instance_id": f"{task.project_id}__{task.id}__v{tv.version_number}",
            "task_id": task.id,
            "task_version_id": tv.id,
            "version": tv.version_number,
            "base_commit": view["base_commit"],
            "tree_digest": view["tree_digest"],
            "archetype": view["archetype"],
            "lifecycle_state": view["lifecycle_state"],
            "instruction_md": view["instruction_md"],
            "test_file_path": view["test_file_path"],
            "test_code": view["test_code"],
            "patch_diff": view["reference_patch_diff"],
            "validation": view["validation"],
            "provenance": view["provenance"],
        }
        bundle_art = self._store_artifact(actor, task.project_id, json.dumps(bundle, indent=2), ArtifactClassification.EXPORT_BUNDLE, "application/json")
        self.record_audit(actor, "task_version.exported", "task_version", tv.id, {"include_solution": include_solution, "artifact_id": bundle_art.id})
        bundle["export_artifact_id"] = bundle_art.id
        bundle["export_sha256"] = bundle_art.sha256
        return bundle

    def export_harbor_package(
        self,
        actor: Actor,
        task_version_id: str,
        output_dir: Optional[str | Path] = None,
    ) -> Dict[str, Any]:
        """Materializes a 17-file Harbor v0.25.x multi-step package and runs 3-gate quality checks."""
        self.assert_role(actor, {"member", "reviewer", "admin"}, "export harbor package")
        tv = self.session.get(TaskVersion, task_version_id)
        if not tv:
            raise NotFoundError(f"TaskVersion not found: {task_version_id}")
        task = self.session.get(Task, tv.task_id)
        if not task or task.organization_id != actor.org_id:
            raise NotFoundError(f"TaskVersion not found: {task_version_id}")

        proj = self.get_project(actor, task.project_id)
        rev = self.session.get(RepositoryRevision, tv.revision_id)
        if not rev:
            raise NotFoundError("Associated RepositoryRevision missing")

        view = self.get_task_version_view(actor, task.id, tv.version_number)
        env_info = EnvironmentDetector(rev.snapshot_path).inspect()

        req = TaskRequirement(
            task_id=task.id,
            title=task.title,
            archetype=TaskArchetype(tv.archetype),
            target_file=tv.target_file,
            target_symbol=tv.target_symbol,
            instruction_md=view["instruction_md"],
            acceptance_criteria=view["acceptance_criteria"],
        )
        sol = TaskSolution(
            task_id=task.id,
            patch_diff=view["reference_patch_diff"] or "",
            modified_content="",
            test_file_path=tv.test_file_path,
            test_code=view["test_code"],
        )
        val_report: Optional[ValidationMatrixReport] = None
        if view.get("validation") and view["validation"].get("report"):
            val_report = ValidationMatrixReport.model_validate(view["validation"]["report"])

        harbor_root = Path(output_dir or (config.output_dir / "harbor_packages")).resolve()
        packager = HarborPackager(harbor_root)
        pkg_dir = packager.export_harbor_package(
            req=req,
            sol=sol,
            repo_name=proj.name,
            baseline_repository=proj.source_locator,
            baseline_commit=rev.commit_sha,
            primary_language=env_info.get("primary_language", "python"),
            test_framework=env_info.get("test_framework", "pytest"),
            regression_command=env_info.get("regression_command", "python -m pytest -q"),
            val_report=val_report,
            baseline_commit_date=rev.fetched_at.isoformat(),
        )
        zip_bytes = HarborPackager.build_zip_bytes(pkg_dir)
        zip_art = self._store_artifact(actor, proj.id, zip_bytes, ArtifactClassification.EXPORT_BUNDLE, "application/zip", proj.retention_days)

        gates = ThreeGateEvaluator().evaluate_package(
            package_dir=pkg_dir,
            req=req,
            sol=sol,
            val_report=val_report,
            regression_command=env_info.get("regression_command", "python -m pytest -q"),
            baseline_test_count=len(env_info.get("baseline_test_files", [])),
        )
        self.record_audit(
            actor,
            "task_version.harbor_exported",
            "task_version",
            tv.id,
            {"package_dir": str(pkg_dir), "lint_score": f"{gates.lint_result.passed_count}/{gates.lint_result.total_checks}"},
        )
        return {
            "task_version_id": tv.id,
            "package_name": pkg_dir.name,
            "package_dir": str(pkg_dir),
            "zip_artifact_id": zip_art.id,
            "zip_sha256": zip_art.sha256,
            "zip_bytes": len(zip_bytes),
            "harbor_version": "0.25.x",
            "schema_version": "1.4",
            "quality_gates": gates.to_dict(),
        }

    def build_harbor_zip_bytes(self, actor: Actor, task_version_id: str) -> tuple[str, bytes]:
        res = self.export_harbor_package(actor, task_version_id)
        pkg_dir = Path(res["package_dir"])
        return f"{pkg_dir.name}.zip", HarborPackager.build_zip_bytes(pkg_dir)

    # ------------------------------------------------------------------
    # Janitor / Retention Cleanup
    # ------------------------------------------------------------------
    def run_janitor(self, actor: Actor) -> Dict[str, int]:
        self.assert_role(actor, {"admin"}, "run janitor")
        now = _utcnow()
        expired = list(
            self.session.scalars(
                select(ArtifactRecord).where(
                    ArtifactRecord.organization_id == actor.org_id,
                    ArtifactRecord.retention_until.is_not(None),
                    ArtifactRecord.retention_until < now,
                )
            ).all()
        )
        deleted_records = 0
        deleted_blobs = 0
        for rec in expired:
            sha = rec.sha256
            self.session.delete(rec)
            deleted_records += 1
            still_used = self.session.scalar(select(ArtifactRecord).where(ArtifactRecord.sha256 == sha))
            if not still_used:
                if self.artifact_store.delete_blob_if_unreferenced(sha):
                    deleted_blobs += 1

        # Clean stray staging dirs inside workspace_repos
        cleaned_staging = 0
        if self.resolver.snapshots_dir.exists():
            for p in self.resolver.snapshots_dir.iterdir():
                if p.is_dir() and p.name.startswith("."):
                    shutil.rmtree(p, ignore_errors=True)
                    cleaned_staging += 1

        self.record_audit(actor, "admin.janitor", "organization", actor.org_id, {
            "deleted_records": deleted_records,
            "deleted_blobs": deleted_blobs,
            "cleaned_staging": cleaned_staging,
        })
        return {
            "deleted_records": deleted_records,
            "deleted_blobs": deleted_blobs,
            "cleaned_staging": cleaned_staging,
        }
