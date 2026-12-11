"""Application tracker + upskill heatmap (SkillBridge ATS).

Ideas re-implemented from AienTech/dossier (AGPL-3.0; no code copied): one
profile drives every application, each application keeps its status history,
and a dashboard shows the funnel. Ideas from ai-job-search-dev/ai-job-search
(MIT): a deterministic dedup key per posting, follow-up reminders for
applications that went quiet, outcomes written back as memory so later scoring
can be calibrated, and an upskill heatmap across all tracked postings.

Stored as one JSON file in the custom data dir (local, git-ignored).
"""

import hashlib
import json
import uuid
from collections import Counter
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

from app.skillbridge import profile_memory as mem
from app.skillbridge.datasets import custom_dir
from app.skillbridge.fit import evaluate_fit

STATUSES = ("saved", "applied", "interview", "offer", "hired", "rejected", "withdrawn")
ACTIVE = ("saved", "applied", "interview", "offer")
FOLLOW_UP_DAYS = 10
MAX_APPLICATIONS = 1_000


def _path() -> Path:
    return custom_dir() / "applications.json"


def _load() -> list[dict[str, Any]]:
    p = _path()
    if not p.is_file():
        return []
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []


def _save(apps: list[dict[str, Any]]) -> None:
    p = _path()
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(apps, indent=2), encoding="utf-8")


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def job_key(company: str, role: str) -> str:
    """Deterministic dedup key: readable slug, length-capped, hash-disambiguated."""
    full = f"{mem.slugify(company, 'company')}_{mem.slugify(role, 'role')}"
    if len(full) <= 60:
        return full
    digest = hashlib.sha1(full.encode("utf-8")).hexdigest()[:8]
    return f"{full[:51].rstrip('-_')}-{digest}"


def list_applications() -> list[dict[str, Any]]:
    return sorted(_load(), key=lambda a: a["updated"], reverse=True)


def get_application(app_id: str) -> dict[str, Any] | None:
    return next((a for a in _load() if a["id"] == app_id), None)


def _fit_snapshot(jd_text: str) -> dict[str, Any] | None:
    text = mem.profile_text()
    if len(text) < 20:
        return None
    fit = evaluate_fit(jd_text, text, mem.get_preferences())
    return {k: fit[k] for k in ("overall", "verdict", "ats_score", "gaps", "strengths")}


def create_application(
    company: str,
    role: str,
    jd_text: str,
    *,
    url: str = "",
    deadline: str | None = None,
    status: str = "saved",
    notes: str = "",
) -> dict[str, Any]:
    if status not in STATUSES:
        raise ValueError(f"status must be one of {', '.join(STATUSES)}")
    if deadline:
        date.fromisoformat(deadline)  # raises ValueError on bad input
    apps = _load()
    if len(apps) >= MAX_APPLICATIONS:
        raise ValueError(f"At most {MAX_APPLICATIONS} applications.")
    key = job_key(company, role)
    if any(a["key"] == key for a in apps):
        raise KeyError(f"You already track {company} / {role}.")
    app = {
        "id": uuid.uuid4().hex[:12],
        "key": key,
        "company": company.strip(),
        "role": role.strip(),
        "url": url.strip(),
        "jd_text": jd_text,
        "deadline": deadline,
        "status": status,
        "notes": notes,
        "fit": _fit_snapshot(jd_text),
        "events": [{"status": status, "at": _now(), "note": "created"}],
        "created": _now(),
        "updated": _now(),
    }
    apps.append(app)
    _save(apps)
    return app


def update_application(
    app_id: str, *, status: str | None = None, note: str = "", notes: str | None = None
) -> dict[str, Any]:
    apps = _load()
    app = next((a for a in apps if a["id"] == app_id), None)
    if app is None:
        raise KeyError("Application not found.")
    if status is not None:
        if status not in STATUSES:
            raise ValueError(f"status must be one of {', '.join(STATUSES)}")
        if status != app["status"]:
            app["status"] = status
            app["events"].append({"status": status, "at": _now(), "note": note})
            if status in ("interview", "offer", "hired", "rejected"):
                _remember(app, status, note)
    if notes is not None:
        app["notes"] = notes[:5000]
    app["updated"] = _now()
    _save(apps)
    return app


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
    apps = _load()
    kept = [a for a in apps if a["id"] != app_id]
    _save(kept)
    return len(kept) != len(apps)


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


def clear_applications() -> None:
    _path().unlink(missing_ok=True)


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
            item["company"], item["role"], ds.jds[item["jd"]], status="saved"
        )
        for status in item["history"]:
            update_application(app["id"], status=status, note="demo")
        made.append(app["id"])
    return {"profile_entries": mem.count_entries(), "applications": len(made)}
