"""User-created schedules, run by APScheduler 3.11 inside the API process.

Off unless ``CAREERNEXUS_SCHEDULER=on``: there is no background service and
nothing starts at login. When on, it starts and stops with the API, and a
lease row in SQLite makes sure only one process runs schedules (a second API
process sees the lease and stays idle). Schedules run at most hourly.
"""

import logging
import os
import uuid
from datetime import timedelta
from typing import Any

from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.interval import IntervalTrigger
from sqlalchemy import select

from app.careernexus.models import Schedule, SchedulerLease, utcnow
from app.careernexus.store import Store

logger = logging.getLogger(__name__)
MIN_INTERVAL_MINUTES = 60
LEASE_SECONDS = 120


def enabled() -> bool:
    return os.environ.get("CAREERNEXUS_SCHEDULER", "off").strip().lower() in (
        "on",
        "1",
        "true",
    )


def acquire_lease(store: Store, owner: str, seconds: int = LEASE_SECONDS) -> bool:
    now = utcnow()
    with store.session() as s:
        lease = s.get(SchedulerLease, 1)
        if lease is None:
            s.add(
                SchedulerLease(
                    id=1, owner=owner, until=now + timedelta(seconds=seconds)
                )
            )
            return True
        if lease.owner == owner or lease.until <= now:
            lease.owner = owner
            lease.until = now + timedelta(seconds=seconds)
            return True
        return False


def release_lease(store: Store, owner: str) -> None:
    with store.session() as s:
        lease = s.get(SchedulerLease, 1)
        if lease is not None and lease.owner == owner:
            s.delete(lease)


def create_schedule(
    store: Store,
    name: str,
    workflow_type: str,
    run_input: dict[str, Any],
    interval_minutes: int,
) -> dict[str, Any]:
    if interval_minutes < MIN_INTERVAL_MINUTES:
        raise ValueError(f"Schedules run at most every {MIN_INTERVAL_MINUTES} minutes.")
    with store.session() as s:
        row = Schedule(id=uuid.uuid4().hex, name=name[:100], workflow_type=workflow_type,
                       input=run_input, interval_minutes=interval_minutes)  # fmt: skip
        s.add(row)
        s.flush()
        return schedule_dict(row)


def schedule_dict(row: Schedule) -> dict[str, Any]:
    return {
        "id": row.id,
        "name": row.name,
        "workflow_type": row.workflow_type,
        "input": row.input,
        "interval_minutes": row.interval_minutes,
        "enabled": bool(row.enabled),
        "last_run_id": row.last_run_id,
        "last_run_at": row.last_run_at.isoformat() if row.last_run_at else None,
    }


class NexusScheduler:
    def __init__(self, store: Store, supervisor: Any) -> None:
        self.store = store
        self.supervisor = supervisor
        self.owner = uuid.uuid4().hex[:12]
        self._scheduler: BackgroundScheduler | None = None
        self.active = False

    def start(self) -> bool:
        """Start if this process wins the lease. Returns whether it is active."""
        if not acquire_lease(self.store, self.owner):
            logger.info("CareerNexus scheduler: another process holds the lease.")
            return False
        sched = BackgroundScheduler(
            timezone="UTC",
            job_defaults={
                "coalesce": True,
                "max_instances": 1,
                "misfire_grace_time": 600,
            },
        )
        sched.add_job(
            self._heartbeat, IntervalTrigger(seconds=LEASE_SECONDS // 2), id="lease"
        )
        self._scheduler = sched
        self.sync()
        sched.start()
        self.active = True
        return True

    def sync(self) -> None:
        """Mirror the schedules table into APScheduler jobs."""
        if self._scheduler is None:
            return
        with self.store.session() as s:
            rows = s.scalars(select(Schedule)).all()
            wanted = {r.id: r.interval_minutes for r in rows if r.enabled}
        for job in self._scheduler.get_jobs():
            if job.id != "lease" and job.id not in wanted:
                job.remove()
        for sid, minutes in wanted.items():
            self._scheduler.add_job(self.fire, IntervalTrigger(minutes=minutes), args=[sid],
                                    id=sid, replace_existing=True)  # fmt: skip

    def fire(self, schedule_id: str) -> str | None:
        """Start one run for a schedule (also used by tests and 'run now')."""
        if not acquire_lease(self.store, self.owner):
            self.stop()
            return None
        with self.store.session() as s:
            row = s.get(Schedule, schedule_id)
            if row is None or not row.enabled:
                return None
            workflow_type, run_input, name = (
                row.workflow_type,
                dict(row.input),
                row.name,
            )
        run_id = self.supervisor.start_run(
            workflow_type, f"Scheduled: {name}", run_input
        )
        with self.store.session() as s:
            row = s.get(Schedule, schedule_id)
            row.last_run_id = run_id
            row.last_run_at = utcnow()
        self.supervisor.execute(run_id)
        return run_id

    def _heartbeat(self) -> None:
        if not acquire_lease(self.store, self.owner):
            logger.warning("CareerNexus scheduler lost its lease; stopping.")
            self.stop()

    def stop(self) -> None:
        if self._scheduler is not None and self._scheduler.running:
            self._scheduler.shutdown(wait=False)
        self._scheduler = None
        if self.active:
            release_lease(self.store, self.owner)
        self.active = False
