"""The "discover_and_prepare" workflow: the first NexusFlow vertical slice.

load_profile -> discover_jobs -> verify_dedupe -> match -> select_opportunity
-> prepare_resume (optional AI rewording, see ai_rewrite.py) -> validate_resume
-> request_review (waits for approval)

Nothing here submits an application. The last step asks the user to approve
the package (job, destination, resume version); submitting stays manual and
is recorded with evidence through the applications API.
"""

from typing import Any

from sqlalchemy import select
from sqlalchemy.dialects.sqlite import insert as sqlite_insert

from app.careernexus import ai_rewrite, approvals, evaluation, job_sources, jobs
from app.careernexus.applications import advance, advance_through, get_or_create
from app.careernexus.matching import ELIGIBLE, UNKNOWN, match_posting
from app.careernexus.models import (
    ApprovalRequest,
    CareerApplication,
    CareerEvidence,
    JobMatch,
    JobPosting,
    JobSource,
    ResumeVersion,
    utcnow,
)
from app.careernexus.profile import CandidateProfile, load_profile
from app.careernexus.resume_prep import prepare_resume, validate_resume
from app.careernexus.state import ApplicationStatus as AS
from app.careernexus.supervisor import (
    Blocked,
    RunContext,
    TaskSpec,
    ValidationFailed,
    WaitingApproval,
    Workflow,
)

WORKFLOW = "discover_and_prepare"
MAX_JOBS_PER_SOURCE = 50
APPROVAL_ACTION = "approve_application_package"


def _profile(ctx: RunContext) -> CandidateProfile:
    profile = load_profile(ctx.state["profile_id"])
    if profile is None:
        raise Blocked(
            "No profile yet: add your experience in the SkillBridge profile first."
        )
    if ctx.state["profile_version"] and profile.version != ctx.state["profile_version"]:
        raise Blocked(
            "The profile changed during this run. Start a new run so the resume "
            "matches the profile you approved."
        )
    return profile


def _jd_text(job: JobPosting) -> str:
    return f"{job.title}\n{job.company}\nLocation: {job.location}\n\n{job.description}"


def load_profile_task(ctx: RunContext) -> dict[str, Any]:
    profile = _profile(ctx)
    with ctx.store.session() as s:
        rows = [
            {
                "profile_version": profile.version,
                "evidence_id": ev.evidence_id,
                "uri": ev.uri,
                "section": ev.section,
                "text": ev.text,
            }  # fmt: skip
            for ev in profile.evidence
        ]
        s.execute(sqlite_insert(CareerEvidence).values(rows).on_conflict_do_nothing())
    ctx.state["profile_version"] = profile.version
    ctx.state["preferences_version"] = profile.preferences_version
    ctx.state["evidence_references"] = sorted({ev.uri for ev in profile.evidence})
    return {
        "profile_version": profile.version,
        "preferences_version": profile.preferences_version,
        "summary": {
            "evidence_lines": len(profile.evidence),
            "entries": len(profile.entries),
        },
    }


def discover_jobs_task(ctx: RunContext) -> dict[str, Any]:
    requested = ctx.input.get("sources") or []
    job_ids = list(ctx.input.get("job_ids") or [])
    with ctx.store.session() as s:
        if not requested and not job_ids:
            requested = [
                {
                    "provider": r.provider,
                    "board": r.board,
                    "company": r.company,
                    "region": r.region,
                }
                for r in s.scalars(select(JobSource).where(JobSource.enabled == 1))
            ]
        known = set(s.scalars(select(JobPosting.id).where(JobPosting.id.in_(job_ids))))
    missing = [j for j in job_ids if j not in known]
    if not requested and not job_ids:
        raise Blocked(
            "No job sources: add a company board to the watchlist or import a posting."
        )
    report: list[dict[str, Any]] = []
    counts = {"created": 0, "updated": 0, "duplicate_url": 0}
    found: list[str] = [j for j in job_ids if j in known]
    if requested:
        factory = ctx.http_client_factory or job_sources.make_client
        client = factory()
        try:
            for src in requested:
                entry = {"provider": src["provider"], "board": src["board"]}
                if not ctx.spend("http_requests"):
                    entry.update(status="skipped", error="Request budget used up.")
                    report.append(entry)
                    continue
                try:
                    raw = job_sources.fetch_board(
                        client, src["provider"], src["board"],
                        src.get("company") or src["board"], src.get("region", "global"),
                    )  # fmt: skip
                except (job_sources.SourceError, ValueError) as exc:
                    entry.update(status="error", error=str(exc))
                    report.append(entry)
                    continue
                with ctx.store.session() as s:
                    for item in raw[:MAX_JOBS_PER_SOURCE]:
                        posting, outcome = jobs.upsert(s, item, origin="live")
                        counts[outcome] += 1
                        if posting.id not in found:
                            found.append(posting.id)
                    s.execute(
                        JobSource.__table__.update()
                        .where(
                            JobSource.provider == src["provider"],
                            JobSource.board == src["board"],
                        )
                        .values(last_fetched_at=utcnow())
                    )
                entry.update(
                    status="ok", count=len(raw), kept=min(len(raw), MAX_JOBS_PER_SOURCE)
                )
                report.append(entry)
        finally:
            client.close()
        if all(r["status"] == "error" for r in report) and not found:
            raise RuntimeError(
                "Every job source failed: " + "; ".join(r["error"] for r in report)
            )
    return {
        "job_ids": found,
        "sources": report,
        "missing_job_ids": missing,
        "summary": {
            "jobs": len(found),
            **counts,
            "sources_ok": sum(r["status"] == "ok" for r in report),
        },  # fmt: skip
    }


def verify_dedupe_task(ctx: RunContext) -> dict[str, Any]:
    ids = ctx.results["discover_jobs"]["job_ids"]
    candidates: list[str] = []
    rejected: list[dict[str, Any]] = []
    duplicates: list[dict[str, str]] = []
    seen_urls: dict[str, str] = {}
    with ctx.store.session() as s:
        for job in s.scalars(select(JobPosting).where(JobPosting.id.in_(ids))):
            if job.verification == "rejected":
                rejected.append({"id": job.id, "notes": job.verification_notes})
                continue
            if job.canonical_url and job.canonical_url in seen_urls:
                duplicates.append(
                    {"id": job.id, "same_as": seen_urls[job.canonical_url]}
                )
                continue
            if job.canonical_url:
                seen_urls[job.canonical_url] = job.id
            if job.possible_duplicate_of:
                duplicates.append(
                    {"id": job.id, "possible_duplicate_of": job.possible_duplicate_of}
                )
            candidates.append(job.id)
    limit = int(ctx.input.get("max_candidates") or 25)
    return {
        "candidates": candidates[:limit],
        "rejected": rejected,
        "duplicates": duplicates,
        "summary": {
            "candidates": min(len(candidates), limit),
            "rejected": len(rejected),
            "flagged_duplicates": len(duplicates),
        },  # fmt: skip
    }


def _reposts(s: Any, job: JobPosting, now: Any) -> int:
    """Other postings with the same company and title seen in the last 90 days."""
    since = now - evaluation.REPOST_WINDOW
    rows = s.scalars(
        select(JobPosting.id).where(
            JobPosting.company == job.company,
            JobPosting.title == job.title,
            JobPosting.id != job.id,
            JobPosting.fetched_at >= since,
        )
    ).all()
    return len(rows)


def match_task(ctx: RunContext) -> dict[str, Any]:
    profile = _profile(ctx)
    now = utcnow()
    rows: list[dict[str, Any]] = []
    with ctx.store.session() as s:
        for jid in ctx.results["verify_dedupe"]["candidates"]:
            job = s.get(JobPosting, jid)
            # Postings are third-party text: match on the guarded copy.
            guard = evaluation.guard_text(job.description)
            m = match_posting(job.title, job.company, job.location, guard["clean"],
                              profile.text, profile.preferences)  # fmt: skip
            ev = evaluation.evaluate_offer(
                m, title=job.title, description=guard["clean"], provider=job.provider,
                verification=job.verification, posted_at=job.posted_at,
                prefs=profile.preferences, now=now, reposts_90d=_reposts(s, job, now),
                guard=guard,
            )  # fmt: skip
            m["evaluation"] = ev
            s.add(JobMatch(run_id=ctx.run_id, job_id=jid, profile_version=profile.version,
                           ats_score=m["ats_score"], fit_score=m["fit_score"],
                           verdict=m["verdict"], eligibility=m["eligibility"], details=m))  # fmt: skip
            rows.append({"job_id": jid, "title": job.title, "company": job.company,
                         "verification": job.verification, "ats_score": m["ats_score"],
                         "fit_score": m["fit_score"], "verdict": m["verdict"],
                         "eligibility": m["eligibility"],
                         "eligibility_reasons": m["eligibility_reasons"],
                         "band": ev["band"]["label"], "decision": ev["decision"],
                         "legitimacy": ev["legitimacy"]["tier"],
                         "legitimacy_signals": [x["signal"] + ": " + x["note"]
                                                for x in ev["legitimacy"]["signals"]
                                                if x["concern"] == "yes"],
                         "confidence": ev["confidence"]["tier"],
                         "confidence_gaps": ev["confidence"]["gaps"],
                         "integrity": ev["integrity"]["verdict"]})  # fmt: skip
    rows.sort(key=lambda r: (-r["fit_score"], -r["ats_score"]))
    return {
        "matches": rows,
        "summary": {
            "matched": len(rows),
            "eligible": sum(r["eligibility"] == ELIGIBLE for r in rows),
            "unknown": sum(r["eligibility"] == UNKNOWN for r in rows),
            "ineligible": sum(r["eligibility"] == "ineligible" for r in rows),
            "research_first": sum(
                r["decision"] == evaluation.RESEARCH_FIRST for r in rows
            ),
        },
    }


def select_task(ctx: RunContext) -> dict[str, Any]:
    allowed = {ELIGIBLE} | (
        {UNKNOWN} if ctx.input.get("allow_unknown_eligibility") else set()
    )
    min_fit = float(ctx.input.get("min_fit_score", 45))
    open_statuses = {AS.DISCOVERED, AS.SHORTLISTED, AS.PREPARING}
    with ctx.store.session() as s:
        in_progress = {
            a.job_id: a.status
            for a in s.scalars(select(CareerApplication))
            if a.status not in open_statuses
        }
    picks = [
        m for m in ctx.results["match"]["matches"]
        if m["eligibility"] in allowed and m["fit_score"] >= min_fit
        and m["job_id"] not in in_progress
        # A suspicious posting is never picked automatically: research it first.
        and m.get("decision") != evaluation.RESEARCH_FIRST
    ]  # fmt: skip
    skipped = [
        {"job_id": m["job_id"], "status": in_progress[m["job_id"]]}
        for m in ctx.results["match"]["matches"] if m["job_id"] in in_progress
    ]  # fmt: skip
    if not picks:
        reason = "No eligible job reached the minimum fit score."
        if skipped:
            reason += f" {len(skipped)} job(s) skipped: already in review or applied."
        held = ctx.results["match"]["summary"].get("research_first", 0)
        if held:
            reason += f" {held} job(s) held for research: the posting looks suspicious."
        return {"selected": None, "reason": reason, "already_in_progress": skipped,
                "summary": {"selected": None}}  # fmt: skip
    pick = picks[0]
    with ctx.store.session() as s:
        app = get_or_create(s, pick["job_id"])
        advance_through(s, app, [AS.DISCOVERED, AS.SHORTLISTED], by="nexusflow")
        app_id = app.id
    return {"selected": pick, "application_id": app_id, "already_in_progress": skipped,
            "summary": {"selected": pick["job_id"], "title": pick["title"],
                        "company": pick["company"], "fit_score": pick["fit_score"]}}  # fmt: skip


def prepare_resume_task(ctx: RunContext) -> dict[str, Any]:
    sel = ctx.results["select_opportunity"]
    if not sel.get("selected"):
        return {"skipped": True, "summary": {"skipped": True}}
    profile = _profile(ctx)
    with ctx.store.session() as s:
        job = s.get(JobPosting, sel["selected"]["job_id"])
        existing = s.scalar(select(ResumeVersion).where(
            ResumeVersion.run_id == ctx.run_id, ResumeVersion.job_id == job.id))  # fmt: skip
        job_id, job_title, jd_text = job.id, job.title, _jd_text(job)
        app = get_or_create(s, job.id)
        advance_through(s, app, [AS.SHORTLISTED, AS.PREPARING], by="nexusflow")
        rv_id = existing.id if existing else None
    ai_report: dict[str, Any] | None = None
    if rv_id is None:
        draft = prepare_resume(profile, jd_text)
        if ctx.input.get("ai_rewrite"):
            if ctx.spend("llm_calls"):
                draft, ai_report = ai_rewrite.rewrite_draft(
                    ctx.store, ctx.run_id, draft, profile, job_title
                )
            else:
                ai_report = {
                    "status": "skipped",
                    "reason": "The run's AI call budget is 0.",
                }
        with ctx.store.session() as s:
            rv = ResumeVersion(
                id=f"rv_{ctx.run_id[:12]}_{job_id[:8]}", run_id=ctx.run_id, job_id=job_id,
                profile_version=profile.version, content=draft["content"],
                content_hash=draft["content_hash"], claims=draft["claims"],
                validation={"matched_skills": draft["matched_skills"],
                            "unsupported_job_skills": draft["unsupported_job_skills"],
                            **({"ai_rewrite": ai_report} if ai_report else {})},
                status="draft",
            )  # fmt: skip
            s.add(rv)
            rv_id = rv.id
    with ctx.store.session() as s:
        rv = s.get(ResumeVersion, rv_id)
        claims, ai_report = len(rv.claims), rv.validation.get("ai_rewrite")
    ctx.state["artifact_references"].append(f"resume_version:{rv_id}")
    summary: dict[str, Any] = {"resume_version_id": rv_id, "claims": claims}
    if ai_report:
        summary["ai"] = {k: ai_report.get(k) for k in
                         ("status", "reason", "accepted", "cost_usd", "price_known")}  # fmt: skip
    return {"resume_version_id": rv_id, "summary": summary}


def validate_resume_task(ctx: RunContext) -> dict[str, Any]:
    prep = ctx.results["prepare_resume"]
    if prep.get("skipped"):
        return {"skipped": True, "summary": {"skipped": True}}
    profile = _profile(ctx)
    with ctx.store.session() as s:
        rv = s.get(ResumeVersion, prep["resume_version_id"])
        job = s.get(JobPosting, rv.job_id)
        report = validate_resume(rv.content, rv.claims, profile, _jd_text(job))
        rv.validation = {**rv.validation, **report}
        rv.status = "valid" if report["valid"] else "invalid"
        if report["valid"]:
            app = get_or_create(s, job.id)
            app.resume_version_id = rv.id
            advance(s, app, AS.READY_FOR_REVIEW, by="nexusflow")
    if not report["valid"]:
        raise ValidationFailed(
            "Resume failed validation: " + "; ".join(report["errors"][:3])
        )
    return {"valid": True, "warnings": report["warnings"],
            "summary": {"valid": True, "warnings": len(report["warnings"])}}  # fmt: skip


def _binding(s: Any, rv_id: str) -> dict[str, Any]:
    rv = s.get(ResumeVersion, rv_id)
    job = s.get(JobPosting, rv.job_id)
    return {
        "action": APPROVAL_ACTION,
        "job_id": job.id,
        "employer": job.company,
        "destination": job.apply_url or job.canonical_url,
        "resume_version_id": rv.id,
        "resume_content_hash": rv.content_hash,
        "answers": {},
        "attachments": [f"resume_version:{rv.id}"],
    }


def request_review_task(ctx: RunContext) -> dict[str, Any]:
    prep = ctx.results["prepare_resume"]
    if prep.get("skipped"):
        return {"skipped": True, "summary": {"skipped": True}}
    with ctx.store.session() as s:
        binding = _binding(s, prep["resume_version_id"])
        approval = s.scalar(
            select(ApprovalRequest)
            .where(
                ApprovalRequest.run_id == ctx.run_id,
                ApprovalRequest.action == APPROVAL_ACTION,
            )
            .order_by(ApprovalRequest.created_at.desc())
        )
        if approval is None:
            approval = approvals.create(s, binding, run_id=ctx.run_id)
        approvals.refresh(approval)
        status, approval_id = approval.status, approval.id
        if status == approvals.APPROVED:
            approvals.consume(s, approval_id, binding)
            advance(s, get_or_create(s, binding["job_id"]), AS.APPROVED, by="user",
                    note=f"approval {approval_id}")  # fmt: skip
            status = approvals.CONSUMED
    if status == approvals.PENDING:
        raise WaitingApproval(approval_id)
    if status == approvals.EXPIRED:
        raise Blocked("The approval expired. Start a new run to review it again.")
    if approval_id in ctx.state["pending_approvals"]:
        ctx.state["pending_approvals"].remove(approval_id)
    decision = "approved" if status == approvals.CONSUMED else "rejected"
    return {"approval_id": approval_id, "decision": decision,
            "summary": {"decision": decision}}  # fmt: skip


def _require(*keys: str) -> Any:
    def check(result: dict[str, Any]) -> None:
        missing = [k for k in keys if k not in result]
        if missing:
            raise ValidationFailed(f"Result is missing {', '.join(missing)}.")

    return check


def build_workflow() -> Workflow:
    return Workflow(
        name=WORKFLOW,
        tasks=[
            TaskSpec(
                "load_profile", load_profile_task, _require("profile_version"), 15, 0
            ),
            TaskSpec(
                "discover_jobs",
                discover_jobs_task,
                _require("job_ids", "sources"),
                120,
                2,
            ),
            TaskSpec(
                "verify_dedupe", verify_dedupe_task, _require("candidates"), 30, 0
            ),
            TaskSpec("match", match_task, _require("matches"), 120, 1),
            TaskSpec("select_opportunity", select_task, _require("selected"), 15, 0),
            TaskSpec("prepare_resume", prepare_resume_task, None, 90, 1),
            TaskSpec("validate_resume", validate_resume_task, None, 30, 0),
            TaskSpec("request_review", request_review_task, None, 15, 0),
        ],
        allowed_tools=[
            "profile.read",
            "jobs.fetch_public_board",
            "jobs.store",
            "skillbridge.match",
            "resume.prepare",
            "llm.rewrite_bullets",
            "resume.validate",
            "approval.request",
        ],  # fmt: skip
        budget={"http_requests": 10, "llm_calls": 1},
    )


def make_supervisor(store: Any, **kwargs: Any) -> Any:
    from app.careernexus.supervisor import Supervisor

    return Supervisor(store, {WORKFLOW: build_workflow()}, **kwargs)
