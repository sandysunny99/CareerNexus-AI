"""Process-wide NexusFlow objects, built on first use."""

import asyncio
import logging
import threading
from typing import Any

from app.careernexus.scheduler import NexusScheduler
from app.careernexus.scheduler import enabled as scheduler_enabled
from app.careernexus.store import Store, get_store
from app.careernexus.supervisor import Supervisor
from app.careernexus.workflow import make_supervisor

logger = logging.getLogger(__name__)
_lock = threading.Lock()
_supervisor: Supervisor | None = None
_scheduler: NexusScheduler | None = None
_background: set[asyncio.Task[Any]] = set()


def store() -> Store:
    return get_store()


def supervisor() -> Supervisor:
    global _supervisor
    with _lock:
        if _supervisor is None or _supervisor.store is not get_store():
            _supervisor = make_supervisor(get_store())
        return _supervisor


def reset(sup: Supervisor | None = None) -> None:
    """Drop cached objects (tests); optionally install a supervisor."""
    global _supervisor, _scheduler
    with _lock:
        _supervisor = sup
        if _scheduler is not None:
            _scheduler.stop()
        _scheduler = None


def run_in_background(run_id: str) -> None:
    """Execute a run off the event loop, tied to this request's process."""
    sup = supervisor()

    async def _go() -> None:
        try:
            await asyncio.to_thread(sup.execute, run_id)
        except Exception:
            logger.exception("NexusFlow run %s crashed", run_id)

    task = asyncio.get_running_loop().create_task(_go())
    _background.add(task)
    task.add_done_callback(_background.discard)


def scheduler() -> NexusScheduler | None:
    return _scheduler


def start_scheduler() -> bool:
    """Called from the API lifespan; does nothing unless explicitly enabled."""
    global _scheduler
    if not scheduler_enabled():
        return False
    sup = supervisor()
    with _lock:
        if _scheduler is None:
            _scheduler = NexusScheduler(get_store(), sup)
    return _scheduler.start()


def stop_scheduler() -> None:
    global _scheduler
    if _scheduler is not None:
        _scheduler.stop()
        _scheduler = None
