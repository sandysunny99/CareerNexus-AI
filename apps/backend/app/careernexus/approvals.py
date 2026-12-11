"""Approval requests bound to an exact payload.

An approval covers one action on one job, employer, destination, resume
version, set of answers and attachments, until it expires. Any change to
that payload changes its hash, so an approval cannot be reused for
something the user did not see. Each approval can be consumed once.
"""

import hashlib
import json
import uuid
from datetime import timedelta
from typing import Any

from sqlalchemy.orm import Session

from app.careernexus.models import ApprovalRequest, utcnow

BINDING_FIELDS = (
    "action",
    "job_id",
    "employer",
    "destination",
    "resume_version_id",
    "resume_content_hash",
    "answers",
    "attachments",
)
PENDING, APPROVED, REJECTED, EXPIRED, CONSUMED = (
    "PENDING",
    "APPROVED",
    "REJECTED",
    "EXPIRED",
    "CONSUMED",
)
DEFAULT_TTL = timedelta(days=3)


class ApprovalError(ValueError):
    """The approval is missing, expired, already used or for another payload."""


def payload_hash(binding: dict[str, Any]) -> str:
    missing = [f for f in BINDING_FIELDS if f not in binding]
    if missing:
        raise ApprovalError(f"Approval binding is missing: {', '.join(missing)}.")
    canonical = json.dumps(
        {f: binding[f] for f in BINDING_FIELDS}, sort_keys=True, separators=(",", ":")
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def create(
    session: Session,
    binding: dict[str, Any],
    run_id: str | None = None,
    ttl: timedelta = DEFAULT_TTL,
) -> ApprovalRequest:
    approval = ApprovalRequest(
        id=uuid.uuid4().hex,
        run_id=run_id,
        action=binding["action"],
        binding={f: binding[f] for f in BINDING_FIELDS},
        payload_hash=payload_hash(binding),
        status=PENDING,
        expires_at=utcnow() + ttl,
    )
    session.add(approval)
    session.flush()
    return approval


def refresh(approval: ApprovalRequest) -> ApprovalRequest:
    if approval.status in (PENDING, APPROVED) and utcnow() >= approval.expires_at:
        approval.status = EXPIRED
    return approval


def decide(
    session: Session, approval_id: str, approve: bool, shown_hash: str, note: str = ""
) -> ApprovalRequest:
    """Record the user's decision on the payload they were shown."""
    approval = session.get(ApprovalRequest, approval_id)
    if approval is None:
        raise ApprovalError("Approval not found.")
    refresh(approval)
    if approval.status != PENDING:
        raise ApprovalError(f"Approval is {approval.status.lower()}, not pending.")
    if shown_hash != approval.payload_hash:
        raise ApprovalError("The payload changed since it was shown; review it again.")
    approval.status = APPROVED if approve else REJECTED
    approval.decided_at = utcnow()
    approval.note = note[:500] or None
    return approval


def consume(
    session: Session, approval_id: str, binding: dict[str, Any]
) -> ApprovalRequest:
    """Use an approval for exactly the payload it was given for, once."""
    approval = session.get(ApprovalRequest, approval_id)
    if approval is None:
        raise ApprovalError("Approval not found.")
    refresh(approval)
    if approval.status != APPROVED:
        raise ApprovalError(f"Approval is {approval.status.lower()}, not approved.")
    if payload_hash(binding) != approval.payload_hash:
        raise ApprovalError("This action differs from what was approved.")
    approval.status = CONSUMED
    approval.consumed_at = utcnow()
    return approval


def approval_dict(a: ApprovalRequest) -> dict[str, Any]:
    refresh(a)
    return {
        "id": a.id,
        "run_id": a.run_id,
        "action": a.action,
        "binding": a.binding,
        "payload_hash": a.payload_hash,
        "status": a.status,
        "expires_at": a.expires_at.isoformat(),
        "decided_at": a.decided_at.isoformat() if a.decided_at else None,
        "consumed_at": a.consumed_at.isoformat() if a.consumed_at else None,
        "note": a.note,
    }
