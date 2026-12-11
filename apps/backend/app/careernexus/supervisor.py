"""NexusFlow supervisor: runs a fixed task graph with persisted checkpoints.

Each task has a timeout, a retry limit with exponential backoff, an
idempotency key and a structured result. After every task the run state is
checkpointed in SQLite, so a restart continues from the last completed task.
Side effects go through ``ledger.execute_once``, so a restart never repeats
an approved action: an interrupted one becomes "unknown" and waits for the
user. A lease stops two workers from running the same run.

The graph is a plain list today (one workflow, sequential). The state shape
matches LangGraph's checkpointed-state model so the engine can be swapped
later without changing the API or the stored data (see docs/DECISIONS.md).
"""

import concurrent.futures
import logging
import threading
import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import timedelta
from typing import Any

from sqlalchemy import select, update

from app.careernexus.ledger import OutcomeUnknown
from app.careernexus.models import AgentRun, AgentTask, RunEvent, utcnow
from app.careernexus.state import (
    TERMINAL_RUN,
    RunState,
    RunStatus,
    TaskStatus,
    check_task_transition,
)
from app.careernexus.store import Store

logger = logging.getLogger(__name__)

LEASE = timedelta(minutes=5)
DEFAULT_DEADLINE = timedelta(minutes=30)
BACKOFF_BASE_S = 2.0
BACKOFF_CAP_S = 30.0


class Blocked(Exception):
    """The task cannot go on until the user fixes something (no retry)."""


class WaitingApproval(Exception):
    def __init__(self, approval_id: str) -> None:
        super().__init__(approval_id)
        self.approval_id = approval_id


class ValidationFailed(Exception):
    """A task produced a result that failed its checks."""


@dataclass
class RunContext:
    store: Store
    run_id: str
    input: dict[str, Any]
    state: RunState
    results: dict[str, dict[str, Any]]
    http_client_factory: Callable[[], Any] | None = None

    def spend(self, budget: str, amount: int = 1) -> bool:
        left = self.state["remaining_budget"].get(budget, 0)
        if left < amount:
            return False
        self.state["remaining_budget"][budget] = left - amount
        return True


Handler = Callable[[RunContext], dict[str, Any]]


@dataclass
class TaskSpec:
    name: str
    handler: Handler
    validator: Callable[[dict[str, Any]], None] | None = None
    timeout_s: float = 30.0
    max_retries: int = 0


@dataclass
class Workflow:
    name: str
    tasks: list[TaskSpec]
    allowed_tools: list[str] = field(default_factory=list)
    budget: dict[str, int] = field(default_factory=dict)


class Supervisor:
    def __init__(
        self,
        store: Store,
        workflows: dict[str, Workflow],
        *,
        backoff_base_s: float = BACKOFF_BASE_S,
        http_client_factory: Callable[[], Any] | None = None,
    ) -> None:
        self.store = store
        self.workflows = workflows
        self.backoff_base_s = backoff_base_s
        self.http_client_factory = http_client_factory
        self.worker_id = uuid.uuid4().hex[:12]
        self._local_locks: dict[str, threading.Lock] = {}
        self._locks_guard = threading.Lock()

    # ------------------------------------------------------------ create / read

    def start_run(
        self,
        workflow_type: str,
        user_goal: str,
        run_input: dict[str, Any],
        *,
        profile_id: str = "default",
        deadline: timedelta = DEFAULT_DEADLINE,
    ) -> str:
        wf = self.workflows.get(workflow_type)
        if wf is None:
            raise ValueError(f"Unknown workflow '{workflow_type}'.")
        run_id = uuid.uuid4().hex
        now = utcnow()
        budget = dict(wf.budget)
        for key in budget:
            if isinstance(run_input.get(f"max_{key}"), int):
                budget[key] = max(0, min(budget[key], run_input[f"max_{key}"]))
        state: RunState = {
            "run_id": run_id,
            "profile_id": profile_id,
            "workflow_type": workflow_type,
            "user_goal": user_goal,
            "profile_version": None,
            "preferences_version": None,
            "task_graph": [
                {"name": t.name, "depends_on": [wf.tasks[i - 1].name] if i else []}
                for i, t in enumerate(wf.tasks)
            ],
            "current_stage": None,
            "agent_results": {},
            "evidence_references": [],
            "artifact_references": [],
            "pending_approvals": [],
            "allowed_tools": list(wf.allowed_tools),
            "remaining_budget": budget,
            "execution_deadline": (now + deadline).isoformat(),
            "errors": [],
            "checkpoint_reference": 0,
            "status": RunStatus.QUEUED,
        }
        with self.store.session() as s:
            s.add(
                AgentRun(
                    id=run_id,
                    profile_id=profile_id,
                    workflow_type=workflow_type,
                    user_goal=user_goal,
                    status=RunStatus.QUEUED,
                    input=run_input,
                    state=dict(state),
                    deadline=now + deadline,
                )
            )
            s.flush()
            for seq, spec in enumerate(wf.tasks):
                s.add(
                    AgentTask(
                        id=uuid.uuid4().hex,
                        run_id=run_id,
                        name=spec.name,
                        seq=seq,
                        status=TaskStatus.QUEUED,
                        max_retries=spec.max_retries,
                        timeout_s=spec.timeout_s,
                        idempotency_key=f"{run_id}:{spec.name}",
                    )
                )
            self._emit(s, run_id, "run_created", {"workflow_type": workflow_type})
        return run_id

    def get_run(self, run_id: str) -> dict[str, Any] | None:
        with self.store.session() as s:
            run = s.get(AgentRun, run_id)
            if run is None:
                return None
            tasks = s.scalars(
                select(AgentTask)
                .where(AgentTask.run_id == run_id)
                .order_by(AgentTask.seq)
            ).all()
            return {
                "id": run.id,
                "workflow_type": run.workflow_type,
                "user_goal": run.user_goal,
                "status": run.status,
                "current_stage": run.current_stage,
                "input": run.input,
                "state": run.state,
                "checkpoint": run.checkpoint_seq,
                "cancel_requested": bool(run.cancel_requested),
                "created_at": run.created_at.isoformat(),
                "updated_at": run.updated_at.isoformat(),
                "tasks": [
                    {
                        "name": t.name,
                        "status": t.status,
                        "attempts": t.attempts,
                        "max_retries": t.max_retries,
                        "timeout_s": t.timeout_s,
                        "idempotency_key": t.idempotency_key,
                        "result": t.result,
                        "error": t.error,
                        "started_at": t.started_at.isoformat()
                        if t.started_at
                        else None,
                        "finished_at": t.finished_at.isoformat()
                        if t.finished_at
                        else None,
                    }
                    for t in tasks
                ],
            }

    def list_runs(self, limit: int = 50) -> list[dict[str, Any]]:
        with self.store.session() as s:
            runs = s.scalars(
                select(AgentRun).order_by(AgentRun.created_at.desc()).limit(limit)
            ).all()
            return [
                {
                    "id": r.id,
                    "workflow_type": r.workflow_type,
                    "user_goal": r.user_goal,
                    "status": r.status,
                    "current_stage": r.current_stage,
                    "created_at": r.created_at.isoformat(),
                    "updated_at": r.updated_at.isoformat(),
                }
                for r in runs
            ]

    def events(
        self, run_id: str, after: int = 0, limit: int = 200
    ) -> list[dict[str, Any]]:
        with self.store.session() as s:
            rows = s.scalars(
                select(RunEvent)
                .where(RunEvent.run_id == run_id, RunEvent.id > after)
                .order_by(RunEvent.id)
                .limit(limit)
            ).all()
            return [
                {
                    "id": e.id,
                    "type": e.type,
                    "payload": e.payload,
                    "at": e.created_at.isoformat(),
                }
                for e in rows
            ]

    # ------------------------------------------------------------ control

    def cancel(self, run_id: str) -> str:
        with self.store.session() as s:
            run = s.get(AgentRun, run_id)
            if run is None:
                raise KeyError(run_id)
            if run.status in TERMINAL_RUN:
                return run.status
            run.cancel_requested = 1
            if run.status != RunStatus.RUNNING or self._lease_expired(run):
                self._finish_cancel(s, run)
            self._emit(s, run_id, "cancel_requested", {})
            return run.status

    def resume(self, run_id: str) -> str:
        """Re-queue a run that is waiting, blocked, failed or orphaned."""
        with self.store.session() as s:
            run = s.get(AgentRun, run_id)
            if run is None:
                raise KeyError(run_id)
            if run.status in (RunStatus.COMPLETED, RunStatus.CANCELLED):
                raise ValueError(
                    f"Run is {run.status.lower()}; start a new run instead."
                )
            if run.status == RunStatus.RUNNING and not self._lease_expired(run):
                return run.status
            if utcnow() >= run.deadline:
                run.deadline = utcnow() + DEFAULT_DEADLINE
            run.status = RunStatus.QUEUED
            run.lease_owner = None
            run.lease_until = None
            self._emit(s, run_id, "run_resumed", {})
        return RunStatus.QUEUED

    # ------------------------------------------------------------ execution

    def execute(self, run_id: str) -> str:
        """Run tasks until the run finishes, waits or blocks. Returns the run status."""
        lock = self._lock_for(run_id)
        if not lock.acquire(blocking=False):
            return RunStatus.RUNNING
        try:
            if not self._claim(run_id):
                with self.store.session() as s:
                    run = s.get(AgentRun, run_id)
                    return run.status if run else "NOT_FOUND"
            return self._loop(run_id)
        finally:
            lock.release()

    def _loop(self, run_id: str) -> str:
        with self.store.session() as s:
            run = s.get(AgentRun, run_id)
            wf = self.workflows[run.workflow_type]
            run_input = dict(run.input)
            state: RunState = dict(run.state)  # type: ignore[assignment]
            done = s.scalars(
                select(AgentTask).where(
                    AgentTask.run_id == run_id, AgentTask.status == TaskStatus.COMPLETED
                )
            ).all()
            results = {t.name: dict(t.result or {}) for t in done}
        ctx = RunContext(
            self.store, run_id, run_input, state, results, self.http_client_factory
        )
        for spec in wf.tasks:
            if spec.name in results:
                continue
            outcome = self._run_task(ctx, spec)
            if outcome is not None:
                return outcome
        with self.store.session() as s:
            run = s.get(AgentRun, run_id)
            self._set_run(s, run, ctx.state, RunStatus.COMPLETED)
            self._emit(s, run_id, "run_completed", {})
        return RunStatus.COMPLETED

    def _run_task(self, ctx: RunContext, spec: TaskSpec) -> str | None:
        """Run one task to completion. Returns a run status when the run stops."""
        while True:
            with self.store.session() as s:
                run = s.get(AgentRun, ctx.run_id)
                task = self._task(s, ctx.run_id, spec.name)
                if run.cancel_requested:
                    if task.status not in (TaskStatus.COMPLETED,):
                        self._task_status(task, TaskStatus.CANCELLED, force=True)
                    self._finish_cancel(s, run, ctx.state)
                    return RunStatus.CANCELLED
                if utcnow() >= run.deadline:
                    task.error = "Run deadline passed."
                    self._task_status(task, TaskStatus.FAILED, force=True)
                    ctx.state["errors"].append({"task": spec.name, "error": task.error})
                    self._set_run(s, run, ctx.state, RunStatus.FAILED)
                    self._emit(s, ctx.run_id, "run_failed", {"reason": "deadline"})
                    return RunStatus.FAILED
                recovered = task.status == TaskStatus.RUNNING
                self._task_status(task, TaskStatus.RUNNING, force=recovered)
                task.attempts += 1
                task.started_at = utcnow()
                task.error = None
                run.current_stage = spec.name
                run.lease_until = utcnow() + LEASE
                ctx.state["current_stage"] = spec.name
                run.state = dict(ctx.state)
                attempt = task.attempts
                self._emit(
                    s, ctx.run_id, "task_started",
                    {"task": spec.name, "attempt": attempt, "recovered": recovered},
                )  # fmt: skip
            try:
                result = self._call_with_timeout(spec, ctx)
                with self.store.session() as s:
                    task = self._task(s, ctx.run_id, spec.name)
                    self._task_status(task, TaskStatus.VALIDATING)
                if spec.validator:
                    spec.validator(result)
            except WaitingApproval as wait:
                return self._park(ctx, spec, TaskStatus.WAITING_APPROVAL,
                                  RunStatus.WAITING_APPROVAL, approval_id=wait.approval_id)  # fmt: skip
            except Blocked as exc:
                return self._park(
                    ctx, spec, TaskStatus.BLOCKED, RunStatus.BLOCKED, error=str(exc)
                )
            except OutcomeUnknown as exc:
                return self._park(ctx, spec, TaskStatus.BLOCKED, RunStatus.BLOCKED,
                                  error=f"Outcome unknown: {exc}")  # fmt: skip
            except Exception as exc:  # retryable failure, timeout or failed validation
                message = _safe_error(exc)
                logger.warning(
                    "Task %s of run %s failed: %s", spec.name, ctx.run_id, exc
                )
                with self.store.session() as s:
                    run = s.get(AgentRun, ctx.run_id)
                    task = self._task(s, ctx.run_id, spec.name)
                    task.error = message
                    task.finished_at = utcnow()
                    if task.status == TaskStatus.RUNNING and isinstance(
                        exc, ValidationFailed
                    ):
                        self._task_status(task, TaskStatus.VALIDATING)
                    if attempt <= spec.max_retries:
                        self._task_status(task, TaskStatus.RETRYING)
                        self._emit(s, ctx.run_id, "task_retrying",
                                   {"task": spec.name, "attempt": attempt, "error": message})  # fmt: skip
                    else:
                        self._task_status(task, TaskStatus.FAILED)
                        ctx.state["errors"].append(
                            {"task": spec.name, "error": message}
                        )
                        self._set_run(s, run, ctx.state, RunStatus.FAILED)
                        self._emit(
                            s,
                            ctx.run_id,
                            "run_failed",
                            {"task": spec.name, "error": message},
                        )
                        return RunStatus.FAILED
                delay = min(BACKOFF_CAP_S, self.backoff_base_s * 2 ** (attempt - 1))
                time.sleep(delay)
                continue
            with self.store.session() as s:
                run = s.get(AgentRun, ctx.run_id)
                task = self._task(s, ctx.run_id, spec.name)
                self._task_status(task, TaskStatus.COMPLETED)
                task.result = result
                task.finished_at = utcnow()
                ctx.results[spec.name] = result
                ctx.state["agent_results"][spec.name] = result.get("summary", {})
                run.checkpoint_seq += 1
                ctx.state["checkpoint_reference"] = run.checkpoint_seq
                ctx.state["status"] = RunStatus.RUNNING
                run.state = dict(ctx.state)
                run.updated_at = utcnow()
                self._emit(s, ctx.run_id, "task_completed",
                           {"task": spec.name, "summary": result.get("summary", {}),
                            "checkpoint": run.checkpoint_seq})  # fmt: skip
            return None

    def _park(
        self,
        ctx: RunContext,
        spec: TaskSpec,
        task_status: TaskStatus,
        run_status: RunStatus,
        *,
        error: str | None = None,
        approval_id: str | None = None,
    ) -> str:
        with self.store.session() as s:
            run = s.get(AgentRun, ctx.run_id)
            task = self._task(s, ctx.run_id, spec.name)
            self._task_status(task, task_status, force=True)
            task.error = error
            if approval_id and approval_id not in ctx.state["pending_approvals"]:
                ctx.state["pending_approvals"].append(approval_id)
            if error:
                ctx.state["errors"].append({"task": spec.name, "error": error})
            self._set_run(s, run, ctx.state, run_status)
            self._emit(s, ctx.run_id, "run_" + run_status.lower(),
                       {"task": spec.name, "error": error, "approval_id": approval_id})  # fmt: skip
        return run_status

    def _call_with_timeout(self, spec: TaskSpec, ctx: RunContext) -> dict[str, Any]:
        pool = concurrent.futures.ThreadPoolExecutor(max_workers=1)
        try:
            future = pool.submit(spec.handler, ctx)
            try:
                result = future.result(timeout=spec.timeout_s)
            except concurrent.futures.TimeoutError as exc:
                raise TimeoutError(
                    f"{spec.name} timed out after {spec.timeout_s:g}s."
                ) from exc
        finally:
            pool.shutdown(wait=False, cancel_futures=True)
        if not isinstance(result, dict):
            raise ValidationFailed(f"{spec.name} returned no structured result.")
        return result

    # ------------------------------------------------------------ helpers

    def _lock_for(self, run_id: str) -> threading.Lock:
        with self._locks_guard:
            return self._local_locks.setdefault(run_id, threading.Lock())

    @staticmethod
    def _lease_expired(run: AgentRun) -> bool:
        return run.lease_until is None or run.lease_until <= utcnow()

    def _claim(self, run_id: str) -> bool:
        now = utcnow()
        with self.store.session() as s:
            claimed = s.execute(
                update(AgentRun)
                .where(
                    AgentRun.id == run_id,
                    (AgentRun.status == RunStatus.QUEUED)
                    | (
                        (AgentRun.status == RunStatus.RUNNING)
                        & (
                            (AgentRun.lease_until.is_(None))
                            | (AgentRun.lease_until <= now)
                        )
                    ),
                )
                .values(
                    status=RunStatus.RUNNING,
                    lease_owner=self.worker_id,
                    lease_until=now + LEASE,
                    updated_at=now,
                )
            ).rowcount
            if claimed:
                self._emit(s, run_id, "run_started", {"worker": self.worker_id})
            return bool(claimed)

    @staticmethod
    def _task(s: Any, run_id: str, name: str) -> AgentTask:
        return s.scalar(
            select(AgentTask).where(AgentTask.run_id == run_id, AgentTask.name == name)
        )

    @staticmethod
    def _task_status(task: AgentTask, new: TaskStatus, force: bool = False) -> None:
        if not force:
            check_task_transition(TaskStatus(task.status), new)
        task.status = new

    def _set_run(
        self, s: Any, run: AgentRun, state: RunState, status: RunStatus
    ) -> None:
        state["status"] = status
        run.status = status
        run.state = dict(state)
        run.updated_at = utcnow()
        if status != RunStatus.RUNNING:
            run.lease_owner = None
            run.lease_until = None

    def _finish_cancel(
        self, s: Any, run: AgentRun, state: RunState | None = None
    ) -> None:
        for task in s.scalars(select(AgentTask).where(AgentTask.run_id == run.id)):
            if task.status in (TaskStatus.QUEUED, TaskStatus.RETRYING,
                               TaskStatus.WAITING_APPROVAL, TaskStatus.BLOCKED):  # fmt: skip
                task.status = TaskStatus.CANCELLED
        self._set_run(s, run, state or dict(run.state), RunStatus.CANCELLED)  # type: ignore[arg-type]
        self._emit(s, run.id, "run_cancelled", {})

    @staticmethod
    def _emit(s: Any, run_id: str, kind: str, payload: dict[str, Any]) -> None:
        s.add(RunEvent(run_id=run_id, type=kind, payload=payload))


def _safe_error(exc: BaseException) -> str:
    """A short message without stack details, safe to store and show."""
    text = str(exc).strip() or type(exc).__name__
    return text[:300]
