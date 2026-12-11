"""Exactly-once guard for side-effecting tool calls.

Before an external action runs, a STARTED row is committed under its
idempotency key. A restart that finds STARTED cannot tell whether the action
happened, so the row becomes UNKNOWN and the action is never repeated
automatically: the user has to check and decide. Only a definite failure
(``DefiniteFailure``) allows another attempt.
"""

import hashlib
import json
from collections.abc import Callable
from typing import Any

from sqlalchemy import select

from app.careernexus.models import ToolExecution, utcnow
from app.careernexus.store import Store


class OutcomeUnknown(RuntimeError):
    """The action may or may not have happened; a person must check."""


class DefiniteFailure(RuntimeError):
    """The action certainly did not happen (for example a 4xx before sending)."""


def request_hash(request: dict[str, Any]) -> str:
    data = json.dumps(request, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(data.encode("utf-8")).hexdigest()


def execute_once(
    store: Store,
    tool: str,
    key: str,
    request: dict[str, Any],
    action: Callable[[], dict[str, Any]],
    run_id: str | None = None,
) -> dict[str, Any]:
    rhash = request_hash(request)
    unknown = False
    with store.session() as s:
        row = s.scalar(
            select(ToolExecution).where(ToolExecution.idempotency_key == key)
        )
        if row is not None:
            if row.request_hash != rhash:
                raise ValueError("Idempotency key reused for a different request.")
            if row.status == "SUCCEEDED":
                return dict(row.response or {})
            if row.status in ("STARTED", "UNKNOWN"):
                row.status = "UNKNOWN"  # committed before raising, below
                row.updated_at = utcnow()
                unknown = True
            else:
                row.status = "STARTED"  # previous attempt failed definitely
                row.updated_at = utcnow()
                unknown = False
        else:
            s.add(
                ToolExecution(
                    run_id=run_id,
                    tool=tool,
                    idempotency_key=key,
                    request_hash=rhash,
                    status="STARTED",
                )  # fmt: skip
            )
    if unknown:
        raise OutcomeUnknown(
            f"{tool}: an earlier attempt did not report back; check before retrying."
        )
    try:
        response = action()
    except DefiniteFailure:
        _finish(store, key, "FAILED", None)
        raise
    except Exception as exc:
        _finish(store, key, "UNKNOWN", {"error": type(exc).__name__})
        raise OutcomeUnknown(f"{tool}: result unknown ({type(exc).__name__}).") from exc
    _finish(store, key, "SUCCEEDED", response)
    return response


def _finish(
    store: Store, key: str, status: str, response: dict[str, Any] | None
) -> None:
    with store.session() as s:
        row = s.scalar(
            select(ToolExecution).where(ToolExecution.idempotency_key == key)
        )
        if row is not None:
            row.status = status
            row.response = response
            row.updated_at = utcnow()
