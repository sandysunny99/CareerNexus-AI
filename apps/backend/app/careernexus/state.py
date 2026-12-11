"""Typed workflow state and the status machines NexusFlow enforces."""

from enum import StrEnum
from typing import Any, TypedDict


class RunStatus(StrEnum):
    QUEUED = "QUEUED"
    RUNNING = "RUNNING"
    WAITING_APPROVAL = "WAITING_APPROVAL"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"
    CANCELLED = "CANCELLED"
    BLOCKED = "BLOCKED"


TERMINAL_RUN = {RunStatus.COMPLETED, RunStatus.FAILED, RunStatus.CANCELLED}


class TaskStatus(StrEnum):
    QUEUED = "QUEUED"
    RUNNING = "RUNNING"
    VALIDATING = "VALIDATING"
    COMPLETED = "COMPLETED"
    WAITING_APPROVAL = "WAITING_APPROVAL"
    RETRYING = "RETRYING"
    FAILED = "FAILED"
    CANCELLED = "CANCELLED"
    BLOCKED = "BLOCKED"


TASK_TRANSITIONS: dict[TaskStatus, set[TaskStatus]] = {
    TaskStatus.QUEUED: {TaskStatus.RUNNING, TaskStatus.CANCELLED},
    TaskStatus.RUNNING: {
        TaskStatus.VALIDATING,
        TaskStatus.RETRYING,
        TaskStatus.FAILED,
        TaskStatus.BLOCKED,
        TaskStatus.WAITING_APPROVAL,
        TaskStatus.CANCELLED,
    },
    TaskStatus.VALIDATING: {
        TaskStatus.COMPLETED,
        TaskStatus.RETRYING,
        TaskStatus.FAILED,
    },
    TaskStatus.RETRYING: {TaskStatus.RUNNING, TaskStatus.CANCELLED},
    TaskStatus.WAITING_APPROVAL: {
        TaskStatus.RUNNING,
        TaskStatus.CANCELLED,
        TaskStatus.BLOCKED,
    },
    # A blocked task can be retried once the user fixes the cause (resume).
    TaskStatus.BLOCKED: {TaskStatus.RUNNING, TaskStatus.CANCELLED},
    # A failed task can be retried by an explicit resume.
    TaskStatus.FAILED: {TaskStatus.RUNNING},
    TaskStatus.COMPLETED: set(),
    TaskStatus.CANCELLED: set(),
}


class ApplicationStatus(StrEnum):
    DISCOVERED = "DISCOVERED"
    SHORTLISTED = "SHORTLISTED"
    PREPARING = "PREPARING"
    READY_FOR_REVIEW = "READY_FOR_REVIEW"
    APPROVED = "APPROVED"
    SUBMITTING = "SUBMITTING"
    SUBMITTED = "SUBMITTED"
    SUBMISSION_UNKNOWN = "SUBMISSION_UNKNOWN"
    INTERVIEWING = "INTERVIEWING"
    OFFER = "OFFER"
    HIRED = "HIRED"
    REJECTED = "REJECTED"
    WITHDRAWN = "WITHDRAWN"


_A = ApplicationStatus
APPLICATION_TRANSITIONS: dict[ApplicationStatus, set[ApplicationStatus]] = {
    _A.DISCOVERED: {_A.SHORTLISTED, _A.WITHDRAWN},
    _A.SHORTLISTED: {_A.PREPARING, _A.WITHDRAWN},
    _A.PREPARING: {_A.READY_FOR_REVIEW, _A.SHORTLISTED, _A.WITHDRAWN},
    _A.READY_FOR_REVIEW: {_A.APPROVED, _A.PREPARING, _A.WITHDRAWN},
    _A.APPROVED: {_A.SUBMITTING, _A.SUBMITTED, _A.READY_FOR_REVIEW, _A.WITHDRAWN},
    _A.SUBMITTING: {_A.SUBMITTED, _A.SUBMISSION_UNKNOWN},
    _A.SUBMISSION_UNKNOWN: {_A.SUBMITTED, _A.APPROVED, _A.WITHDRAWN},
    _A.SUBMITTED: {_A.INTERVIEWING, _A.REJECTED, _A.OFFER, _A.WITHDRAWN},
    _A.INTERVIEWING: {_A.OFFER, _A.REJECTED, _A.WITHDRAWN},
    _A.OFFER: {_A.HIRED, _A.REJECTED, _A.WITHDRAWN},
    _A.HIRED: set(),
    _A.REJECTED: set(),
    _A.WITHDRAWN: set(),
}
# Moving to these needs evidence (a confirmation reference); never inferred.
EVIDENCE_REQUIRED = {_A.SUBMITTED}
# What a person may set by hand on their own record, from any status: they are the
# authority on what happened (and may correct a mistake). The approval flow owns
# PREPARING, READY_FOR_REVIEW, APPROVED and SUBMITTING; evidence rules still apply.
USER_SETTABLE = {
    _A.SHORTLISTED, _A.SUBMITTED, _A.INTERVIEWING, _A.OFFER, _A.HIRED,
    _A.REJECTED, _A.WITHDRAWN,
}  # fmt: skip


class InvalidTransition(ValueError):
    """A status change the state machine does not allow."""


def check_user_transition(
    new: ApplicationStatus, evidence: dict[str, Any] | None, *, has_evidence: bool
) -> None:
    """A change the person makes by hand. ``has_evidence``: SUBMITTED was already evidenced."""
    if new not in USER_SETTABLE:
        raise InvalidTransition(f"{new} is set by the approval flow, not by hand.")
    if (
        new in EVIDENCE_REQUIRED
        and not has_evidence
        and not (evidence and evidence.get("reference"))
    ):
        raise InvalidTransition(
            f"Moving to {new} needs evidence: a confirmation reference "
            "(confirmation email id, portal reference or screenshot path)."
        )


def check_task_transition(old: TaskStatus, new: TaskStatus) -> None:
    if new not in TASK_TRANSITIONS[old]:
        raise InvalidTransition(f"Task cannot move from {old} to {new}.")


def check_application_transition(
    old: ApplicationStatus, new: ApplicationStatus, evidence: dict[str, Any] | None
) -> None:
    if new not in APPLICATION_TRANSITIONS[old]:
        raise InvalidTransition(f"Application cannot move from {old} to {new}.")
    if new in EVIDENCE_REQUIRED and not (evidence and evidence.get("reference")):
        raise InvalidTransition(
            f"Moving to {new} needs evidence: a confirmation reference "
            "(confirmation email id, portal reference or screenshot path)."
        )


class RunState(TypedDict):
    """The checkpointed state of one NexusFlow run (persisted as JSON)."""

    run_id: str
    profile_id: str
    workflow_type: str
    user_goal: str
    profile_version: str | None
    preferences_version: str | None
    task_graph: list[dict[str, Any]]
    current_stage: str | None
    agent_results: dict[str, Any]
    evidence_references: list[str]
    artifact_references: list[str]
    pending_approvals: list[str]
    allowed_tools: list[str]
    remaining_budget: dict[str, int]
    execution_deadline: str
    errors: list[dict[str, Any]]
    checkpoint_reference: int
    status: str
