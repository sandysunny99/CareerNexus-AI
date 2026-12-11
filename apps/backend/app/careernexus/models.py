"""SQLite tables for NexusFlow runs, jobs, resume versions and approvals.

They live in their own database file (``data/careernexus/careernexus.db`` by
default) so the upstream Resume Matcher schema and its migrations stay as
they are.
"""

from datetime import UTC, datetime
from typing import Any

from sqlalchemy import (
    JSON,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


def utcnow() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


class CNBase(DeclarativeBase):
    type_annotation_map = {dict[str, Any]: JSON, list[Any]: JSON}


class AgentRun(CNBase):
    __tablename__ = "cn_agent_runs"

    id: Mapped[str] = mapped_column(String, primary_key=True)
    profile_id: Mapped[str] = mapped_column(String, default="default")
    workflow_type: Mapped[str] = mapped_column(String)
    user_goal: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String, index=True)
    current_stage: Mapped[str | None] = mapped_column(String, nullable=True)
    input: Mapped[dict[str, Any]] = mapped_column(default=dict)
    state: Mapped[dict[str, Any]] = mapped_column(default=dict)
    checkpoint_seq: Mapped[int] = mapped_column(Integer, default=0)
    cancel_requested: Mapped[int] = mapped_column(Integer, default=0)
    # Lease: only the holder may execute the run; a stale lease can be taken over.
    lease_owner: Mapped[str | None] = mapped_column(String, nullable=True)
    lease_until: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    deadline: Mapped[datetime] = mapped_column(DateTime)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class AgentTask(CNBase):
    __tablename__ = "cn_agent_tasks"
    __table_args__ = (UniqueConstraint("idempotency_key"),)

    id: Mapped[str] = mapped_column(String, primary_key=True)
    run_id: Mapped[str] = mapped_column(ForeignKey("cn_agent_runs.id"), index=True)
    name: Mapped[str] = mapped_column(String)
    seq: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    max_retries: Mapped[int] = mapped_column(Integer, default=0)
    timeout_s: Mapped[float] = mapped_column(Float, default=30.0)
    idempotency_key: Mapped[str] = mapped_column(String)
    result: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    started_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class RunEvent(CNBase):
    """Append-only event log; the SSE endpoint replays it from a cursor."""

    __tablename__ = "cn_run_events"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    run_id: Mapped[str] = mapped_column(ForeignKey("cn_agent_runs.id"), index=True)
    type: Mapped[str] = mapped_column(String)
    payload: Mapped[dict[str, Any]] = mapped_column(default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class ToolExecution(CNBase):
    """Ledger of side-effecting tool calls, keyed by idempotency key."""

    __tablename__ = "cn_tool_executions"
    __table_args__ = (UniqueConstraint("idempotency_key"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    run_id: Mapped[str | None] = mapped_column(String, nullable=True, index=True)
    tool: Mapped[str] = mapped_column(String)
    idempotency_key: Mapped[str] = mapped_column(String)
    request_hash: Mapped[str] = mapped_column(String)
    status: Mapped[str] = mapped_column(String)  # STARTED|SUCCEEDED|FAILED|UNKNOWN
    response: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class ApprovalRequest(CNBase):
    __tablename__ = "cn_approvals"

    id: Mapped[str] = mapped_column(String, primary_key=True)
    run_id: Mapped[str | None] = mapped_column(String, nullable=True, index=True)
    action: Mapped[str] = mapped_column(String)
    binding: Mapped[dict[str, Any]] = mapped_column(default=dict)
    payload_hash: Mapped[str] = mapped_column(String)
    status: Mapped[str] = mapped_column(String, index=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    consumed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class JobSource(CNBase):
    """Company registry / watchlist: a public job board the user chose to follow."""

    __tablename__ = "cn_job_sources"
    __table_args__ = (UniqueConstraint("provider", "board"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    provider: Mapped[str] = mapped_column(String)  # greenhouse|lever|ashby
    board: Mapped[str] = mapped_column(String)
    company: Mapped[str] = mapped_column(String)
    region: Mapped[str] = mapped_column(String, default="global")
    enabled: Mapped[int] = mapped_column(Integer, default=1)
    last_fetched_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class JobPosting(CNBase):
    __tablename__ = "cn_job_postings"
    __table_args__ = (UniqueConstraint("provider", "source_job_id"),)

    id: Mapped[str] = mapped_column(String, primary_key=True)
    provider: Mapped[str] = mapped_column(String)  # greenhouse|lever|ashby|manual
    source_job_id: Mapped[str] = mapped_column(String)
    origin: Mapped[str] = mapped_column(String)  # live|manual
    canonical_url: Mapped[str | None] = mapped_column(String, nullable=True, index=True)
    apply_url: Mapped[str | None] = mapped_column(String, nullable=True)
    company: Mapped[str] = mapped_column(String)
    title: Mapped[str] = mapped_column(String)
    location: Mapped[str] = mapped_column(String, default="")
    remote: Mapped[str] = mapped_column(String, default="unknown")  # yes|no|unknown
    description: Mapped[str] = mapped_column(Text)
    posted_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    fetched_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    content_hash: Mapped[str] = mapped_column(String, index=True)
    verification: Mapped[str] = mapped_column(String, default="unverified")
    verification_notes: Mapped[list[Any]] = mapped_column(default=list)
    possible_duplicate_of: Mapped[str | None] = mapped_column(String, nullable=True)


class JobMatch(CNBase):
    __tablename__ = "cn_job_matches"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    run_id: Mapped[str | None] = mapped_column(String, nullable=True, index=True)
    job_id: Mapped[str] = mapped_column(ForeignKey("cn_job_postings.id"), index=True)
    profile_version: Mapped[str] = mapped_column(String)
    ats_score: Mapped[float] = mapped_column(Float)
    fit_score: Mapped[float] = mapped_column(Float)
    verdict: Mapped[str] = mapped_column(String)
    eligibility: Mapped[str] = mapped_column(String)  # eligible|ineligible|unknown
    details: Mapped[dict[str, Any]] = mapped_column(default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class CareerEvidence(CNBase):
    """One line of the approved profile, frozen at a profile version."""

    __tablename__ = "cn_career_evidence"
    __table_args__ = (UniqueConstraint("profile_version", "evidence_id"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    profile_version: Mapped[str] = mapped_column(String, index=True)
    evidence_id: Mapped[str] = mapped_column(String)
    uri: Mapped[str] = mapped_column(String)
    section: Mapped[str] = mapped_column(String)
    text: Mapped[str] = mapped_column(Text)


class ResumeVersion(CNBase):
    __tablename__ = "cn_resume_versions"

    id: Mapped[str] = mapped_column(String, primary_key=True)
    run_id: Mapped[str | None] = mapped_column(String, nullable=True, index=True)
    job_id: Mapped[str] = mapped_column(ForeignKey("cn_job_postings.id"))
    profile_version: Mapped[str] = mapped_column(String)
    content: Mapped[str] = mapped_column(Text)
    content_hash: Mapped[str] = mapped_column(String)
    claims: Mapped[list[Any]] = mapped_column(default=list)
    validation: Mapped[dict[str, Any]] = mapped_column(default=dict)
    status: Mapped[str] = mapped_column(String)  # valid|invalid
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class CareerApplication(CNBase):
    """A pipeline application. Status changes are checked by ``state.py``."""

    __tablename__ = "cn_applications"
    __table_args__ = (UniqueConstraint("job_id"),)

    id: Mapped[str] = mapped_column(String, primary_key=True)
    job_id: Mapped[str] = mapped_column(ForeignKey("cn_job_postings.id"))
    resume_version_id: Mapped[str | None] = mapped_column(String, nullable=True)
    status: Mapped[str] = mapped_column(String, index=True)
    history: Mapped[list[Any]] = mapped_column(default=list)
    # Where the record came from: nexusflow (a run), tracker (added by hand in the
    # SkillBridge tracker), import (the old applications.json) or demo.
    origin: Mapped[str] = mapped_column(String, default="nexusflow")
    # The tracker's company/role dedup key (``skillbridge.applications.job_key``).
    key: Mapped[str | None] = mapped_column(String, nullable=True, index=True)
    notes: Mapped[str] = mapped_column(Text, default="")
    deadline: Mapped[str | None] = mapped_column(String, nullable=True)  # YYYY-MM-DD
    fit: Mapped[dict[str, Any] | None] = mapped_column(nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class LlmUsage(CNBase):
    """One model call: who asked, which model, tokens and cost.

    The row is written before the call (status "started"), so a retried task
    sees it and does not call the model twice for the same run and purpose.
    """

    __tablename__ = "cn_llm_usage"
    __table_args__ = (UniqueConstraint("run_id", "purpose"),)

    id: Mapped[str] = mapped_column(String, primary_key=True)
    run_id: Mapped[str] = mapped_column(String, index=True)
    purpose: Mapped[str] = mapped_column(String)
    model: Mapped[str] = mapped_column(String)
    status: Mapped[str] = mapped_column(String)  # started|ok|failed
    prompt_tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)
    completion_tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)
    cost_usd: Mapped[float | None] = mapped_column(Float, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True)


class Schedule(CNBase):
    __tablename__ = "cn_schedules"

    id: Mapped[str] = mapped_column(String, primary_key=True)
    name: Mapped[str] = mapped_column(String)
    workflow_type: Mapped[str] = mapped_column(String)
    input: Mapped[dict[str, Any]] = mapped_column(default=dict)
    interval_minutes: Mapped[int] = mapped_column(Integer)
    enabled: Mapped[int] = mapped_column(Integer, default=1)
    last_run_id: Mapped[str | None] = mapped_column(String, nullable=True)
    last_run_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class SchedulerLease(CNBase):
    """Single-row lease so only one process runs the scheduler."""

    __tablename__ = "cn_scheduler_lease"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    owner: Mapped[str] = mapped_column(String)
    until: Mapped[datetime] = mapped_column(DateTime)
