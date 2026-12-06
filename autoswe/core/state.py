from enum import Enum
from typing import Dict, Set


class JobState(str, Enum):
    CREATED = "created"
    QUEUED = "queued"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    CANCELLED = "cancelled"
    TIMED_OUT = "timed_out"


class StageState(str, Enum):
    PENDING = "pending"
    RUNNING = "running"
    PASSED = "passed"
    FAILED = "failed"
    SKIPPED = "skipped"


class TaskLifecycleState(str, Enum):
    CANDIDATE = "candidate"
    VALIDATING = "validating"
    VALID = "valid"
    NEEDS_REVIEW = "needs_review"
    APPROVED = "approved"
    PUBLISHED = "published"
    REJECTED = "rejected"
    RETIRED = "retired"


ALLOWED_ROLES = {"member", "reviewer", "admin", "eval_worker"}

_JOB_TRANSITIONS: Dict[JobState, Set[JobState]] = {
    JobState.CREATED: {JobState.QUEUED, JobState.CANCELLED},
    JobState.QUEUED: {JobState.RUNNING, JobState.CANCELLED},
    JobState.RUNNING: {JobState.SUCCEEDED, JobState.FAILED, JobState.CANCELLED, JobState.TIMED_OUT},
    JobState.SUCCEEDED: set(),
    JobState.FAILED: {JobState.QUEUED},
    JobState.CANCELLED: set(),
    JobState.TIMED_OUT: {JobState.QUEUED},
}

_TASK_TRANSITIONS: Dict[TaskLifecycleState, Set[TaskLifecycleState]] = {
    TaskLifecycleState.CANDIDATE: {TaskLifecycleState.VALIDATING, TaskLifecycleState.REJECTED, TaskLifecycleState.RETIRED},
    TaskLifecycleState.VALIDATING: {TaskLifecycleState.VALID, TaskLifecycleState.NEEDS_REVIEW, TaskLifecycleState.REJECTED},
    TaskLifecycleState.VALID: {TaskLifecycleState.NEEDS_REVIEW, TaskLifecycleState.APPROVED, TaskLifecycleState.REJECTED, TaskLifecycleState.VALIDATING, TaskLifecycleState.RETIRED},
    TaskLifecycleState.NEEDS_REVIEW: {TaskLifecycleState.APPROVED, TaskLifecycleState.REJECTED, TaskLifecycleState.VALIDATING, TaskLifecycleState.RETIRED},
    TaskLifecycleState.APPROVED: {TaskLifecycleState.PUBLISHED, TaskLifecycleState.RETIRED, TaskLifecycleState.CANDIDATE},
    TaskLifecycleState.PUBLISHED: {TaskLifecycleState.RETIRED},
    TaskLifecycleState.REJECTED: {TaskLifecycleState.CANDIDATE, TaskLifecycleState.VALIDATING, TaskLifecycleState.RETIRED},
    TaskLifecycleState.RETIRED: set(),
}


def can_transition_job(current: JobState, target: JobState) -> bool:
    return target in _JOB_TRANSITIONS.get(current, set())


def can_transition_task(current: TaskLifecycleState, target: TaskLifecycleState) -> bool:
    return target in _TASK_TRANSITIONS.get(current, set())
