"""CareerNexus API: NexusFlow runs, approvals, Job Radar, applications, schedules.

Original work for CareerNexus AI (Apache-2.0). Mounted under ``/api/v1``.
Job data lives under ``/career/...`` because ``/jobs`` and ``/applications``
already belong to Resume Matcher's job-description store and Kanban tracker.
"""

import asyncio
import json
import logging
from collections.abc import AsyncIterator
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Header, HTTPException, Query
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import select

from app.careernexus import ai_rewrite, job_sources, jobs, runtime
from app.careernexus import approvals as approvals_mod
from app.careernexus import scheduler as sched_mod
from app.careernexus.applications import application_dict, record_by_user
from app.careernexus.matching import match_posting
from app.careernexus.models import (
    ApprovalRequest,
    CareerApplication,
    JobMatch,
    JobPosting,
    JobSource,
    ResumeVersion,
    Schedule,
)
from app.careernexus.profile import load_profile
from app.careernexus.state import (
    TERMINAL_RUN,
    ApplicationStatus,
    InvalidTransition,
    RunStatus,
)
from app.careernexus.workflow import WORKFLOW
from app.database import db

logger = logging.getLogger(__name__)
router = APIRouter(tags=["CareerNexus"])


class SourceIn(BaseModel):
    provider: Literal["greenhouse", "lever", "ashby"]
    board: str = Field(min_length=1, max_length=100)
    company: str = Field(default="", max_length=200)
    region: Literal["global", "eu"] = "global"


class RunCreate(BaseModel):
    workflow_type: Literal["discover_and_prepare"] = WORKFLOW
    user_goal: str = Field(
        default="Find a fitting job and prepare a resume", max_length=500
    )
    sources: list[SourceIn] | None = Field(default=None, max_length=20)
    job_ids: list[str] | None = Field(default=None, max_length=200)
    allow_unknown_eligibility: bool = False
    min_fit_score: float = Field(default=45, ge=0, le=100)
    max_candidates: int = Field(default=25, ge=1, le=200)
    max_http_requests: int | None = Field(default=None, ge=0, le=50)
    max_llm_calls: int | None = Field(default=None, ge=0, le=1)
    ai_rewrite: bool = Field(
        default=False,
        description="Reword experience bullets with the configured AI model. "
        "Sends those bullets (no name or contact lines) to that provider.",
    )
    wait: bool = False


class Decision(BaseModel):
    approve: bool
    payload_hash: str = Field(min_length=64, max_length=64)
    note: str = Field(default="", max_length=500)


class ManualJob(BaseModel):
    company: str = Field(min_length=1, max_length=200)
    title: str = Field(min_length=1, max_length=300)
    description: str = Field(min_length=1, max_length=100_000)
    url: str | None = Field(default=None, max_length=2000)
    location: str = Field(default="", max_length=200)


class SearchIn(BaseModel):
    sources: list[SourceIn] | None = Field(default=None, max_length=10)


class StatusChange(BaseModel):
    status: ApplicationStatus
    evidence: dict[str, str] | None = None
    note: str = Field(default="", max_length=500)


class ScheduleIn(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    interval_minutes: int = Field(ge=sched_mod.MIN_INTERVAL_MINUTES, le=60 * 24 * 7)
    run: RunCreate


class ScheduleUpdate(BaseModel):
    enabled: bool


def _run_input(body: RunCreate) -> dict[str, Any]:
    data = body.model_dump(
        exclude={"wait", "workflow_type", "user_goal"}, exclude_none=True
    )
    if body.sources is not None:
        data["sources"] = [s.model_dump() for s in body.sources]
    return data


def _not_found(what: str) -> HTTPException:
    return HTTPException(status_code=404, detail=f"{what} not found.")


# ------------------------------------------------------------------ runs


@router.post("/agents/runs")
async def create_run(body: RunCreate) -> dict[str, Any]:
    sup = runtime.supervisor()
    run_id = sup.start_run(body.workflow_type, body.user_goal, _run_input(body))
    if body.wait:
        await asyncio.to_thread(sup.execute, run_id)
    else:
        runtime.run_in_background(run_id)
    return sup.get_run(run_id) or {}


@router.get("/agents/runs")
async def list_runs(limit: Annotated[int, Query(ge=1, le=200)] = 50) -> dict[str, Any]:
    return {"runs": runtime.supervisor().list_runs(limit)}


@router.get("/agents/runs/{run_id}")
async def get_run(run_id: str) -> dict[str, Any]:
    run = runtime.supervisor().get_run(run_id)
    if run is None:
        raise _not_found("Run")
    return run


@router.get("/agents/runs/{run_id}/events")
async def run_events(
    run_id: str,
    after: Annotated[int, Query(ge=0)] = 0,
    follow: bool = True,
    last_event_id: Annotated[str | None, Header()] = None,
) -> StreamingResponse:
    """Server-sent events replayed from the persisted event log."""
    sup = runtime.supervisor()
    if sup.get_run(run_id) is None:
        raise _not_found("Run")
    cursor = int(last_event_id) if last_event_id and last_event_id.isdigit() else after

    async def stream() -> AsyncIterator[str]:
        nonlocal cursor
        idle = 0
        while True:
            batch = await asyncio.to_thread(sup.events, run_id, cursor)
            for event in batch:
                cursor = event["id"]
                yield f"id: {event['id']}\nevent: {event['type']}\ndata: {json.dumps(event)}\n\n"
            run = await asyncio.to_thread(sup.get_run, run_id)
            settled = run is None or run["status"] in (
                *TERMINAL_RUN, RunStatus.WAITING_APPROVAL, RunStatus.BLOCKED,
            )  # fmt: skip
            if not follow or (settled and not batch):
                yield "event: end\ndata: {}\n\n"
                return
            idle = 0 if batch else idle + 1
            if idle > 300:  # about five minutes without news
                yield 'event: end\ndata: {"reason": "idle"}\n\n'
                return
            await asyncio.sleep(1.0)

    return StreamingResponse(stream(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache"})  # fmt: skip


@router.post("/agents/runs/{run_id}/cancel")
async def cancel_run(run_id: str) -> dict[str, Any]:
    try:
        status = runtime.supervisor().cancel(run_id)
    except KeyError as exc:
        raise _not_found("Run") from exc
    return {"id": run_id, "status": status}


@router.post("/agents/runs/{run_id}/resume")
async def resume_run(run_id: str, wait: bool = False) -> dict[str, Any]:
    sup = runtime.supervisor()
    try:
        sup.resume(run_id)
    except KeyError as exc:
        raise _not_found("Run") from exc
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    if wait:
        await asyncio.to_thread(sup.execute, run_id)
    else:
        runtime.run_in_background(run_id)
    return sup.get_run(run_id) or {}


# ------------------------------------------------------------------ approvals


@router.get("/approvals")
async def list_approvals(status: str | None = None) -> dict[str, Any]:
    with runtime.store().session() as s:
        stmt = (
            select(ApprovalRequest)
            .order_by(ApprovalRequest.created_at.desc())
            .limit(200)
        )
        rows = [approvals_mod.approval_dict(a) for a in s.scalars(stmt)]
    if status:
        rows = [r for r in rows if r["status"] == status.upper()]
    return {"approvals": rows}


@router.get("/approvals/{approval_id}")
async def get_approval(approval_id: str) -> dict[str, Any]:
    with runtime.store().session() as s:
        a = s.get(ApprovalRequest, approval_id)
        if a is None:
            raise _not_found("Approval")
        return approvals_mod.approval_dict(a)


@router.post("/approvals/{approval_id}/decision")
async def decide_approval(
    approval_id: str, body: Decision, wait: bool = False
) -> dict[str, Any]:
    try:
        with runtime.store().session() as s:
            a = approvals_mod.decide(
                s, approval_id, body.approve, body.payload_hash, body.note
            )
            result = approvals_mod.approval_dict(a)
    except approvals_mod.ApprovalError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    run_id = result["run_id"]
    if run_id:
        sup = runtime.supervisor()
        run = sup.get_run(run_id)
        if run and run["status"] == RunStatus.WAITING_APPROVAL:
            sup.resume(run_id)
            if wait:
                await asyncio.to_thread(sup.execute, run_id)
            else:
                runtime.run_in_background(run_id)
    return result


# ------------------------------------------------------------------ job radar


@router.get("/career/job-sources")
async def list_sources() -> dict[str, Any]:
    with runtime.store().session() as s:
        rows = s.scalars(select(JobSource).order_by(JobSource.company)).all()
        return {"sources": [
            {"id": r.id, "provider": r.provider, "board": r.board, "company": r.company,
             "region": r.region, "enabled": bool(r.enabled),
             "last_fetched_at": r.last_fetched_at.isoformat() if r.last_fetched_at else None}
            for r in rows
        ]}  # fmt: skip


@router.post("/career/job-sources")
async def add_source(body: SourceIn) -> dict[str, Any]:
    try:
        job_sources.check_board(body.board)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    with runtime.store().session() as s:
        existing = s.scalar(select(JobSource).where(
            JobSource.provider == body.provider, JobSource.board == body.board))  # fmt: skip
        if existing is None:
            existing = JobSource(provider=body.provider, board=body.board,
                                 company=body.company or body.board, region=body.region)  # fmt: skip
            s.add(existing)
            s.flush()
        return {"id": existing.id, "provider": existing.provider, "board": existing.board,
                "company": existing.company, "region": existing.region}  # fmt: skip


@router.delete("/career/job-sources/{source_id}")
async def delete_source(source_id: int) -> dict[str, Any]:
    with runtime.store().session() as s:
        row = s.get(JobSource, source_id)
        if row is None:
            raise _not_found("Source")
        s.delete(row)
    return {"deleted": source_id}


@router.post("/career/jobs/search")
async def search_jobs(body: SearchIn) -> dict[str, Any]:
    """Fetch the given boards (or the watchlist) now and store what they list."""
    with runtime.store().session() as s:
        sources = [x.model_dump() for x in body.sources] if body.sources else [
            {"provider": r.provider, "board": r.board, "company": r.company, "region": r.region}
            for r in s.scalars(select(JobSource).where(JobSource.enabled == 1))
        ]  # fmt: skip
    if not sources:
        raise HTTPException(status_code=400, detail="Add a job source first.")

    def _fetch() -> dict[str, Any]:
        report, ids = [], []
        with job_sources.make_client() as client:
            for src in sources[:10]:
                try:
                    raw = job_sources.fetch_board(client, src["provider"], src["board"],
                                                  src["company"] or src["board"], src["region"])  # fmt: skip
                except (job_sources.SourceError, ValueError) as exc:
                    report.append({**src, "status": "error", "error": str(exc)})
                    continue
                with runtime.store().session() as s:
                    for item in raw[:200]:
                        posting, _ = jobs.upsert(s, item, origin="live")
                        ids.append(posting.id)
                report.append({**src, "status": "ok", "count": len(raw)})
        return {"sources": report, "job_ids": ids}

    return await asyncio.to_thread(_fetch)


@router.post("/career/jobs/import")
async def import_job(body: ManualJob) -> dict[str, Any]:
    raw = jobs.manual_job(
        body.company, body.title, body.description, body.url, body.location
    )
    with runtime.store().session() as s:
        posting, outcome = jobs.upsert(s, raw, origin="manual")
        return {"outcome": outcome, "job": jobs.posting_dict(posting)}


@router.get("/career/jobs")
async def list_jobs(
    verification: str | None = None, limit: Annotated[int, Query(ge=1, le=500)] = 100
) -> dict[str, Any]:
    with runtime.store().session() as s:
        stmt = select(JobPosting).order_by(JobPosting.fetched_at.desc()).limit(limit)
        if verification:
            stmt = stmt.where(JobPosting.verification == verification)
        return {"jobs": [jobs.posting_dict(p) for p in s.scalars(stmt)]}


@router.get("/career/jobs/{job_id}")
async def get_job(job_id: str) -> dict[str, Any]:
    with runtime.store().session() as s:
        p = s.get(JobPosting, job_id)
        if p is None:
            raise _not_found("Job")
        return jobs.posting_dict(p, full=True)


@router.post("/career/jobs/{job_id}/verify")
async def verify_job(job_id: str) -> dict[str, Any]:
    """Re-check the stored record (no network call)."""
    with runtime.store().session() as s:
        p = s.get(JobPosting, job_id)
        if p is None:
            raise _not_found("Job")
        raw = job_sources.RawJob(p.provider, p.source_job_id, p.company, p.title,
                                 p.canonical_url, p.apply_url, p.location, p.remote,
                                 p.description, p.posted_at)  # fmt: skip
        p.verification, p.verification_notes = jobs.verify(raw)
        return {
            "id": p.id,
            "verification": p.verification,
            "notes": p.verification_notes,
        }


@router.post("/career/jobs/{job_id}/match")
async def match_job(job_id: str) -> dict[str, Any]:
    profile = load_profile()
    if profile is None:
        raise HTTPException(status_code=409, detail="Add your profile first.")
    with runtime.store().session() as s:
        p = s.get(JobPosting, job_id)
        if p is None:
            raise _not_found("Job")
        m = match_posting(p.title, p.company, p.location, p.description,
                          profile.text, profile.preferences)  # fmt: skip
        s.add(JobMatch(job_id=p.id, profile_version=profile.version, ats_score=m["ats_score"],
                       fit_score=m["fit_score"], verdict=m["verdict"],
                       eligibility=m["eligibility"], details=m))  # fmt: skip
    return {"job_id": job_id, "profile_version": profile.version, **m}


@router.get("/career/resume-versions/{version_id}")
async def get_resume_version(version_id: str) -> dict[str, Any]:
    with runtime.store().session() as s:
        rv = s.get(ResumeVersion, version_id)
        if rv is None:
            raise _not_found("Resume version")
        return {"id": rv.id, "run_id": rv.run_id, "job_id": rv.job_id,
                "profile_version": rv.profile_version, "status": rv.status,
                "content": rv.content, "content_hash": rv.content_hash,
                "claims": rv.claims, "validation": rv.validation,
                "created_at": rv.created_at.isoformat()}  # fmt: skip


# ------------------------------------------------------------------ applications


@router.get("/career/applications")
async def list_applications() -> dict[str, Any]:
    with runtime.store().session() as s:
        rows = s.execute(
            select(CareerApplication, JobPosting.title, JobPosting.company)
            .join(JobPosting, JobPosting.id == CareerApplication.job_id)
            .order_by(CareerApplication.updated_at.desc())
        ).all()
        return {
            "applications": [
                {**application_dict(a), "job_title": title, "company": company}
                for a, title, company in rows
            ]
        }


@router.get("/career/board-cards")
async def list_board_cards() -> dict[str, Any]:
    """Read-only list of the Resume Matcher Kanban cards (the ``/tracker`` board).

    The Kanban keeps its own table (DECISIONS #33): this only lets the agents
    page show those cards next to the pipeline records. A Kanban column is the
    person's own label, or the card a tailoring adds, never submission evidence.
    """
    try:
        cards = await db.list_applications()
    except Exception as exc:  # noqa: BLE001 - logged; clients get a generic message
        logger.error("Could not read the Kanban cards: %s", exc)
        raise HTTPException(
            status_code=500, detail="Could not read the Kanban board."
        ) from exc
    cards.sort(key=lambda c: c.get("updated_at") or "", reverse=True)
    return {
        "cards": [
            {
                key: card.get(key)
                for key in (
                    "application_id",
                    "status",
                    "company",
                    "role",
                    "applied_at",
                    "updated_at",
                )
            }
            for card in cards
        ]
    }


@router.get("/career/applications/{app_id}")
async def get_application(app_id: str) -> dict[str, Any]:
    with runtime.store().session() as s:
        a = s.get(CareerApplication, app_id)
        if a is None:
            raise _not_found("Application")
        return application_dict(a)


@router.post("/career/applications/{app_id}/status")
async def change_application_status(app_id: str, body: StatusChange) -> dict[str, Any]:
    """The user records what happened (``state.USER_SETTABLE``).

    SUBMITTED needs a confirmation reference; the approval flow's own steps
    (PREPARING to SUBMITTING) can't be set by hand.
    """
    with runtime.store().session() as s:
        a = s.get(CareerApplication, app_id)
        if a is None:
            raise _not_found("Application")
        try:
            record_by_user(s, a, body.status, evidence=body.evidence, note=body.note)
        except InvalidTransition as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        return application_dict(a)


# ------------------------------------------------------------------ schedules


@router.get("/schedules")
async def list_schedules() -> dict[str, Any]:
    sched = runtime.scheduler()
    with runtime.store().session() as s:
        rows = [sched_mod.schedule_dict(r) for r in s.scalars(select(Schedule))]
    return {"scheduler_active": bool(sched and sched.active), "schedules": rows}


@router.post("/schedules")
async def create_schedule(body: ScheduleIn) -> dict[str, Any]:
    row = sched_mod.create_schedule(runtime.store(), body.name, body.run.workflow_type,
                                    _run_input(body.run), body.interval_minutes)  # fmt: skip
    sched = runtime.scheduler()
    if sched:
        sched.sync()
    return row


@router.patch("/schedules/{schedule_id}")
async def update_schedule(schedule_id: str, body: ScheduleUpdate) -> dict[str, Any]:
    with runtime.store().session() as s:
        row = s.get(Schedule, schedule_id)
        if row is None:
            raise _not_found("Schedule")
        row.enabled = int(body.enabled)
        out = sched_mod.schedule_dict(row)
    sched = runtime.scheduler()
    if sched:
        sched.sync()
    return out


@router.delete("/schedules/{schedule_id}")
async def delete_schedule(schedule_id: str) -> dict[str, Any]:
    with runtime.store().session() as s:
        row = s.get(Schedule, schedule_id)
        if row is None:
            raise _not_found("Schedule")
        s.delete(row)
    sched = runtime.scheduler()
    if sched:
        sched.sync()
    return {"deleted": schedule_id}


# ------------------------------------------------------------------ integrations


@router.get("/integrations/status")
async def integrations_status() -> dict[str, Any]:
    """Which modes are available. Makes no network calls."""
    from app.skillbridge import ai as sb_ai

    ai = sb_ai.ai_status()
    with runtime.store().session() as s:
        sources = s.scalars(select(JobSource)).all()
    sched = runtime.scheduler()
    return {
        "modes": {
            "core": {"available": True, "detail": "Deterministic matching and resume preparation; no keys."},
            "ai_enhanced": {
                "available": bool(ai["semantic"] or ai["rubric"]),
                "detail": "Optional semantic and rubric scores, and bullet rewording checked against your profile, from your configured provider.",
                "models": {k: v for k, v in ai.items() if k.endswith("model") and v},
            },
            "connected": {
                "available": bool(sources),
                "detail": "Public job boards on your watchlist (Greenhouse, Lever, Ashby).",
            },
        },
        "job_sources": [
            {"provider": r.provider, "board": r.board, "enabled": bool(r.enabled),
             "last_fetched_at": r.last_fetched_at.isoformat() if r.last_fetched_at else None}
            for r in sources
        ],
        "ai_usage": ai_rewrite.usage_summary(runtime.store()),
        "scheduler": {"enabled": sched_mod.enabled(), "active": bool(sched and sched.active)},
        "submission": {"automated": False,
                       "detail": "Applications are submitted by you; record them with evidence."},
    }  # fmt: skip
