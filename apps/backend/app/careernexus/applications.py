"""Pipeline application records with checked status changes."""

import uuid
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.careernexus.models import CareerApplication, utcnow
from app.careernexus.state import (
    ApplicationStatus,
    check_application_transition,
    check_user_transition,
)


def get_or_create(session: Session, job_id: str) -> CareerApplication:
    app = session.scalar(
        select(CareerApplication).where(CareerApplication.job_id == job_id)
    )
    if app is None:
        app = CareerApplication(
            id=uuid.uuid4().hex,
            job_id=job_id,
            status=ApplicationStatus.DISCOVERED,
            history=[
                {"status": "DISCOVERED", "at": utcnow().isoformat(), "by": "nexusflow"}
            ],
        )
        session.add(app)
        session.flush()
    return app


def advance(
    session: Session,
    app: CareerApplication,
    new: ApplicationStatus,
    *,
    by: str,
    evidence: dict[str, Any] | None = None,
    note: str = "",
) -> CareerApplication:
    """Move to ``new`` if allowed. Same-status calls are a no-op (idempotent)."""
    old = ApplicationStatus(app.status)
    if old == new:
        return app
    check_application_transition(old, new, evidence)
    return _move(app, new, by=by, evidence=evidence, note=note)


def _move(
    app: CareerApplication,
    new: ApplicationStatus,
    *,
    by: str,
    evidence: dict[str, Any] | None,
    note: str,
) -> CareerApplication:
    app.status = new
    app.updated_at = utcnow()
    entry: dict[str, Any] = {
        "status": str(new),
        "at": app.updated_at.isoformat(),
        "by": by,
    }
    if evidence:
        entry["evidence"] = evidence
    if note:
        entry["note"] = note[:500]
    app.history = [*app.history, entry]
    return app


def submission_evidenced(app: CareerApplication) -> bool:
    return any(
        e.get("status") == "SUBMITTED" and e.get("evidence") for e in app.history
    )


def record_by_user(
    session: Session,
    app: CareerApplication,
    new: ApplicationStatus,
    *,
    evidence: dict[str, Any] | None = None,
    note: str = "",
) -> CareerApplication:
    """A change the person makes on their own record (``state.USER_SETTABLE``).

    Any status may move to a user-settable one, so mistakes can be corrected;
    SUBMITTED still needs a reference unless an earlier entry already had one.
    """
    if ApplicationStatus(app.status) == new:
        return app
    check_user_transition(new, evidence, has_evidence=submission_evidenced(app))
    return _move(app, new, by="user", evidence=evidence, note=note)


def advance_through(
    session: Session, app: CareerApplication, path: list[ApplicationStatus], by: str
) -> CareerApplication:
    """Walk forward along ``path`` from wherever the record is now; never back."""
    statuses = [ApplicationStatus(s) for s in path]
    current = ApplicationStatus(app.status)
    order = list(ApplicationStatus)
    if current not in statuses and order.index(current) > order.index(statuses[-1]):
        return app
    start = statuses.index(current) + 1 if current in statuses else 0
    for status in statuses[start:]:
        advance(session, app, status, by=by)
    return app


def application_dict(a: CareerApplication) -> dict[str, Any]:
    return {
        "id": a.id,
        "job_id": a.job_id,
        "resume_version_id": a.resume_version_id,
        "origin": a.origin,
        "status": a.status,
        "history": a.history,
        "created_at": a.created_at.isoformat(),
        "updated_at": a.updated_at.isoformat(),
    }
