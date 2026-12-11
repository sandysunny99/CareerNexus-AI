"""Application tracker + upskill heatmap (SkillBridge ATS).

Ideas re-implemented from AienTech/dossier (AGPL-3.0; no code copied): one
profile drives every application, each application keeps its status history,
and a dashboard shows the funnel. Ideas from ai-job-search-dev/ai-job-search
(MIT): a deterministic dedup key per posting, follow-up reminders for
applications that went quiet, outcomes written back as memory so later scoring
can be calibrated, and an upskill heatmap across all tracked postings.

Storage (CareerNexus): the records live in the one application store,
``cn_applications`` in ``careernexus.db``, next to the NexusFlow pipeline, so
the tracker and the Agent Command Center show the same list. This module keeps
the tracker's own words for statuses (saved, applied, interview, offer, hired,
rejected, withdrawn) and maps them to the pipeline's. An older
``applications.json`` is imported once and renamed ``applications.json.migrated``.
"""

import hashlib
import json
import logging
import os
import threading
import uuid
from collections import Counter
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

from sqlalchemy import func, select

from app.careernexus import jobs as cn_jobs
from app.careernexus.applications import record_by_user
from app.careernexus.models import CareerApplication, JobPosting, utcnow
from app.careernexus.state import ApplicationStatus as AS
from app.careernexus.store import Store, get_store
from app.skillbridge import profile_memory as mem
from app.skillbridge.datasets import custom_dir
from app.skillbridge.fit import evaluate_fit

logger = logging.getLogger(__name__)

STATUSES = ("saved", "applied", "interview", "offer", "hired", "rejected", "withdrawn")
ACTIVE = ("saved", "applied", "interview", "offer")
FOLLOW_UP_DAYS = 10
MAX_APPLICATIONS = 1_000

TO_PIPELINE: dict[str, AS] = {
    "saved": AS.SHORTLISTED,
    "applied": AS.SUBMITTED,
    "interview": AS.INTERVIEWING,
    "offer": AS.OFFER,
    "hired": AS.HIRED,
    "rejected": AS.REJECTED,
    "withdrawn": AS.WITHDRAWN,
}
# Pipeline steps before submission all read as "saved" in the tracker.
FROM_PIPELINE: dict[str, str] = {
    **{str(s): "saved" for s in AS},
    **{str(v): k for k, v in TO_PIPELINE.items()},
}
# "applied" set in the tracker is the person's own statement, and is labelled so.
SELF_REPORTED = "self-reported in the application tracker"
_import_lock = threading.Lock()


def _legacy_path() -> Path:
    return custom_dir() / "applications.json"


def _store() -> Store:
    store = get_store()
    _import_legacy(store)
    return store


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def _naive(value: str | None) -> datetime:
    if not value:
        return utcnow()
    dt = datetime.fromisoformat(value)
    return dt.astimezone(UTC).replace(tzinfo=None) if dt.tzinfo else dt


def job_key(company: str, role: str) -> str:
    """Deterministic dedup key: readable slug, length-capped, hash-disambiguated."""
    full = f"{mem.slugify(company, 'company')}_{mem.slugify(role, 'role')}"
    if len(full) <= 60:
        return full
    digest = hashlib.sha1(full.encode("utf-8")).hexdigest()[:8]
    return f"{full[:51].rstrip('-_')}-{digest}"


def _evidence(note: str) -> dict[str, Any]:
    return {"reference": note.strip()[:200] or SELF_REPORTED, "self_reported": True}


def _events(history: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Pipeline history in tracker words; repeated "saved" steps collapse."""
    out: list[dict[str, Any]] = []
    for h in history:
        status = FROM_PIPELINE.get(h.get("status", ""), "saved")
        if out and out[-1]["status"] == status:
            continue
        out.append({"status": status, "at": h["at"], "note": h.get("note", "")})
    return out


def _to_dict(app: CareerApplication, job: JobPosting) -> dict[str, Any]:
    return {
        "id": app.id,
        "key": app.key or job_key(job.company, job.title),
        "company": job.company,
        "role": job.title,
        "url": job.apply_url or job.canonical_url or "",
        "jd_text": job.description,
        "deadline": app.deadline,
        "status": FROM_PIPELINE.get(app.status, "saved"),
        "pipeline_status": app.status,
        "origin": app.origin,
        "notes": app.notes or "",
        "fit": app.fit,
        "events": _events(app.history),
        "created": app.created_at.isoformat(timespec="seconds"),
        "updated": app.updated_at.isoformat(timespec="seconds"),
    }


def _load() -> list[dict[str, Any]]:
    with _store().session() as s:
        rows = s.execute(
            select(CareerApplication, JobPosting).join(
                JobPosting, JobPosting.id == CareerApplication.job_id
            )
        ).all()
        return [_to_dict(a, j) for a, j in rows]


def list_applications() -> list[dict[str, Any]]:
    return sorted(_load(), key=lambda a: a["updated"], reverse=True)


def get_application(app_id: str) -> dict[str, Any] | None:
    with _store().session() as s:
        app = s.get(CareerApplication, app_id)
        if app is None:
            return None
        return _to_dict(app, s.get(JobPosting, app.job_id))


def _fit_snapshot(jd_text: str) -> dict[str, Any] | None:
    text = mem.profile_text()
    if len(text) < 20:
        return None
    fit = evaluate_fit(jd_text, text, mem.get_preferences())
    return {k: fit[k] for k in ("overall", "verdict", "ats_score", "gaps", "strengths")}


def _new_record(
    s: Any,
    company: str,
    role: str,
    jd_text: str,
    url: str,
    *,
    key: str,
    origin: str,
    app_id: str | None = None,
) -> CareerApplication:
    """Store the posting and an application for it; KeyError when already tracked."""
    if s.scalar(select(CareerApplication.id).where(CareerApplication.key == key)):
        raise KeyError(f"You already track {company} / {role}.")
    raw = cn_jobs.manual_job(company, role, jd_text, url or None)
    posting, _ = cn_jobs.upsert(s, raw, origin="manual")
    if s.scalar(
        select(CareerApplication.id).where(CareerApplication.job_id == posting.id)
    ):
        raise KeyError(f"You already track {company} / {role}.")
    if app_id is None or s.get(CareerApplication, app_id) is not None:
        app_id = uuid.uuid4().hex[:12]
    app = CareerApplication(
        id=app_id, job_id=posting.id, status=AS.SHORTLISTED, origin=origin, key=key,
        history=[{"status": str(AS.SHORTLISTED), "at": utcnow().isoformat(),
                  "by": "user", "note": "created"}],
    )  # fmt: skip
    s.add(app)
    s.flush()
    return app


def create_application(
    company: str,
    role: str,
    jd_text: str,
    *,
    url: str = "",
    deadline: str | None = None,
    status: str = "saved",
    notes: str = "",
    origin: str = "tracker",
) -> dict[str, Any]:
    if status not in STATUSES:
        raise ValueError(f"status must be one of {', '.join(STATUSES)}")
    if deadline:
        date.fromisoformat(deadline)  # raises ValueError on bad input
    fit = _fit_snapshot(jd_text)
    with _store().session() as s:
        if s.scalar(select(func.count(CareerApplication.id))) >= MAX_APPLICATIONS:
            raise ValueError(f"At most {MAX_APPLICATIONS} applications.")
        app = _new_record(s, company.strip(), role.strip(), jd_text, url.strip(),
                          key=job_key(company, role), origin=origin)  # fmt: skip
        app.notes, app.deadline, app.fit = notes, deadline, fit
        if status != "saved":
            new = TO_PIPELINE[status]
            record_by_user(s, app, new, note="created",
                           evidence=_evidence("") if new == AS.SUBMITTED else None)  # fmt: skip
        return _to_dict(app, s.get(JobPosting, app.job_id))


def update_application(
    app_id: str, *, status: str | None = None, note: str = "", notes: str | None = None
) -> dict[str, Any]:
    if status is not None and status not in STATUSES:
        raise ValueError(f"status must be one of {', '.join(STATUSES)}")
    with _store().session() as s:
        app = s.get(CareerApplication, app_id)
        if app is None:
            raise KeyError("Application not found.")
        changed = status is not None and FROM_PIPELINE.get(app.status) != status
        if changed:
            new = TO_PIPELINE[status]
            record_by_user(s, app, new, note=note,
                           evidence=_evidence(note) if new == AS.SUBMITTED else None)  # fmt: skip
        if notes is not None:
            app.notes = notes[:5000]
        app.updated_at = utcnow()
        out = _to_dict(app, s.get(JobPosting, app.job_id))
    if changed and status in ("interview", "offer", "hired", "rejected"):
        _remember(out, status, note)
    return out


def _remember(app: dict[str, Any], status: str, note: str) -> None:
    fit = app.get("fit") or {}
    text = (
        f"{app['company']} / {app['role']}: reached '{status}'.\n"
        f"Fit at the time: {fit.get('overall', 'n/a')} ({fit.get('verdict', 'n/a')}), ATS {fit.get('ats_score', 'n/a')}.\n"
        f"Strengths: {', '.join(fit.get('strengths', [])) or 'n/a'}\n"
        f"Gaps: {', '.join(fit.get('gaps', [])) or 'none'}\n"
        + (f"Note: {note}\n" if note else "")
    )
    mem.remember_outcome(
        app["key"], text, {"status": status, "fit": fit, "application_id": app["id"]}
    )


def delete_application(app_id: str) -> bool:
    """Remove the application record. The stored posting stays (runs may cite it)."""
    with _store().session() as s:
        app = s.get(CareerApplication, app_id)
        if app is None:
            return False
        s.delete(app)
        return True


def import_legacy() -> None:
    """Run the one-time import now (the API calls this at startup)."""
    _store()


def _import_legacy(store: Store) -> None:
    """Move an older ``applications.json`` into the store once, then rename it."""
    path = _legacy_path()
    if not path.is_file():
        return
    with _import_lock:
        if not path.is_file():
            return
        try:
            records = json.loads(path.read_text(encoding="utf-8"))
            if not isinstance(records, list):
                raise ValueError("not a list")
        except (OSError, ValueError) as exc:
            logger.warning("Could not read %s, leaving it in place: %s", path, exc)
            return
        imported = skipped = 0
        with store.session() as s:
            for r in records:
                try:
                    _import_one(s, r)
                    imported += 1
                except (KeyError, ValueError, TypeError, AttributeError) as exc:
                    skipped += 1
                    logger.warning("Skipped a tracker record during import: %s", exc)
        os.replace(path, path.with_name(path.name + ".migrated"))
        logger.info("Imported %d tracker records (%d skipped)", imported, skipped)


def _import_one(s: Any, r: dict[str, Any]) -> None:
    """One old record. Everything is parsed before anything is written."""
    company, role = str(r["company"]), str(r["role"])
    history = []
    events = r.get("events") or [
        {"status": r.get("status", "saved"), "at": r.get("created")}
    ]
    for e in events:
        status = TO_PIPELINE.get(e.get("status"), AS.SHORTLISTED)
        entry: dict[str, Any] = {"status": str(status), "at": _naive(e.get("at")).isoformat(),
                                 "by": "user"}  # fmt: skip
        if e.get("note"):
            entry["note"] = str(e["note"])[:500]
        if status == AS.SUBMITTED:
            entry["evidence"] = {"reference": "imported from the SkillBridge tracker "
                                 "(marked applied by you)", "self_reported": True}  # fmt: skip
        history.append(entry)
    deadline = r.get("deadline")
    if deadline:
        date.fromisoformat(deadline)
    created, updated = _naive(r.get("created")), _naive(r.get("updated"))
    app = _new_record(s, company, role, str(r.get("jd_text", "")), str(r.get("url", "")),
                      key=r.get("key") or job_key(company, role),
                      origin="import", app_id=r.get("id"))  # fmt: skip
    app.history = history
    app.status = TO_PIPELINE.get(r.get("status"), AS.SHORTLISTED)
    app.notes = str(r.get("notes") or "")[:5000]
    app.deadline = deadline
    app.fit = r.get("fit") if isinstance(r.get("fit"), dict) else None
    app.created_at, app.updated_at = created, updated


def dashboard(today: date | None = None) -> dict[str, Any]:
    today = today or datetime.now(UTC).date()
    apps = _load()
    by_status = Counter(a["status"] for a in apps)

    def reached(status: str) -> int:
        return sum(1 for a in apps if any(e["status"] == status for e in a["events"]))

    applied = sum(1 for a in apps if any(e["status"] != "saved" for e in a["events"]))
    follow_ups, deadlines = [], []
    for a in apps:
        last = datetime.fromisoformat(a["events"][-1]["at"]).date()
        if a["status"] == "applied" and (today - last).days >= FOLLOW_UP_DAYS:
            follow_ups.append(
                {
                    "id": a["id"],
                    "company": a["company"],
                    "role": a["role"],
                    "days_quiet": (today - last).days,
                }
            )
        if a.get("deadline") and a["status"] == "saved":
            d = date.fromisoformat(a["deadline"])
            if 0 <= (d - today).days <= 7:
                deadlines.append(
                    {
                        "id": a["id"],
                        "company": a["company"],
                        "role": a["role"],
                        "deadline": a["deadline"],
                    }
                )

    def mean_fit(statuses: tuple[str, ...]) -> float | None:
        vals = [
            a["fit"]["overall"]
            for a in apps
            if a.get("fit") and any(e["status"] in statuses for e in a["events"])
        ]
        return round(sum(vals) / len(vals), 1) if vals else None

    interviewed, rejected_only = mean_fit(("interview", "offer", "hired")), None
    rej = [
        a["fit"]["overall"]
        for a in apps
        if a.get("fit")
        and a["status"] == "rejected"
        and not any(e["status"] == "interview" for e in a["events"])
    ]
    if rej:
        rejected_only = round(sum(rej) / len(rej), 1)
    insight = None
    if interviewed is not None and rejected_only is not None:
        insight = (
            f"Applications that reached an interview had a mean fit of {interviewed}, "
            f"against {rejected_only} for straight rejections."
        )
    return {
        "total": len(apps),
        "by_status": {s: by_status.get(s, 0) for s in STATUSES},
        "funnel": [
            {"stage": "Applied", "count": applied},
            {"stage": "Interview", "count": reached("interview")},
            {"stage": "Offer", "count": reached("offer")},
            {"stage": "Hired", "count": reached("hired")},
        ],
        "response_rate": round(100 * reached("interview") / applied, 1)
        if applied
        else None,
        "follow_ups": follow_ups,
        "deadlines": deadlines,
        "calibration": insight,
    }


def upskill(
    include_datasets: bool = False, hours_per_week: float = 8.0
) -> dict[str, Any]:
    """Skill-gap heatmap across tracked (active) applications, plus a plan."""
    from app.skillbridge.datasets import load_dataset
    from app.skillbridge.gap import find_gaps, learning_path
    from app.skillbridge.jd_analyzer import analyse_jd
    from app.skillbridge.resume_profile import build_profile
    from app.skillbridge.taxonomy import load_taxonomy

    text = mem.profile_text()
    if len(text) < 20:
        raise ValueError("Build your profile first (Profile → import a resume).")
    profile = build_profile(text)
    jds = [
        (f"{a['company']} / {a['role']}", a["jd_text"])
        for a in _load()
        if a["status"] in ACTIVE
    ]
    if include_datasets:
        jds += [(k, v) for k, v in load_dataset().jds.items()]
    if not jds:
        raise ValueError("Track at least one application (or include the datasets).")
    taxonomy = load_taxonomy()
    heat: dict[str, dict[str, Any]] = {}
    all_gaps = []
    for label, jd_text in jds:
        for g in find_gaps(analyse_jd(jd_text), profile):
            h = heat.setdefault(
                g.skill,
                {
                    "skill": g.skill,
                    "cluster": g.cluster,
                    "jobs": [],
                    "priority": 0.0,
                    "required_in": 0,
                    "current_level": g.current_level,
                },
            )
            h["jobs"].append(label)
            h["priority"] = round(h["priority"] + g.priority, 3)
            h["required_in"] += int(g.required)
            all_gaps.append(g)
    rows = sorted(heat.values(), key=lambda h: (-len(h["jobs"]), -h["priority"]))
    best: dict[str, Any] = {}
    for g in all_gaps:
        if g.skill not in best or g.priority > best[g.skill].priority:
            best[g.skill] = g
    top = sorted(best.values(), key=lambda g: -heat[g.skill]["priority"])[:8]
    return {
        "jobs_considered": len(jds),
        "heatmap": [
            r
            | {
                "share": round(len(r["jobs"]) / len(jds), 2),
                "hours": taxonomy[r["skill"]].hours if r["skill"] in taxonomy else 20,
            }
            for r in rows
        ],
        "plan": learning_path(top, profile, hours_per_week),
    }


def clear_applications(origin: str = "demo") -> int:
    """Delete the records that came from ``origin`` (the demo by default).

    The store also holds NexusFlow pipeline records and your own, so a demo
    reset never removes those.
    """
    with _store().session() as s:
        rows = s.scalars(
            select(CareerApplication).where(CareerApplication.origin == origin)
        ).all()
        for row in rows:
            s.delete(row)
        return len(rows)


def load_demo(today: date | None = None) -> dict[str, Any]:
    """Seed a synthetic demo profile, preferences and three applications."""
    from app.skillbridge.datasets import SAMPLES_DIR, load_dataset

    demo = json.loads((SAMPLES_DIR / "profile_demo.json").read_text(encoding="utf-8"))
    ds = load_dataset()
    mem.import_resume(ds.resumes[demo["resume"]], source="demo")
    mem.set_preferences(demo["preferences"])
    clear_applications()
    made = []
    for item in demo["applications"]:
        app = create_application(
            item["company"], item["role"], ds.jds[item["jd"]], status="saved",
            origin="demo",
        )  # fmt: skip
        for status in item["history"]:
            update_application(app["id"], status=status, note="demo")
        made.append(app["id"])
    return {"profile_entries": mem.count_entries(), "applications": len(made)}
