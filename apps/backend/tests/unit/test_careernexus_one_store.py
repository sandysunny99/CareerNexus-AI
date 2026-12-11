"""One application store: the SkillBridge tracker and NexusFlow share cn_applications.

Synthetic data only; no network calls.
"""

import json
import sqlite3
from pathlib import Path

import pytest
from sqlalchemy import select

from app.careernexus import jobs
from app.careernexus.applications import (
    advance_through,
    get_or_create,
    record_by_user,
)
from app.careernexus.models import CareerApplication
from app.careernexus.state import ApplicationStatus as AS
from app.careernexus.state import InvalidTransition
from app.careernexus.store import Store, get_store, set_store
from app.skillbridge import applications as tracker

JD = "Backend engineer. Python, FastAPI, PostgreSQL, Docker. Build REST APIs."


@pytest.fixture(autouse=True)
def isolated(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    custom = tmp_path / "custom"
    monkeypatch.setenv("SKILLBRIDGE_DATA_DIR", str(custom))
    monkeypatch.setenv("SKILLBRIDGE_AI", "off")
    set_store(Store(tmp_path / "cn.db"))
    yield custom
    set_store(None)


def _pipeline_record(status_path: list[AS]) -> str:
    """A record as a NexusFlow run leaves it."""
    with get_store().session() as s:
        raw = jobs.manual_job(
            "Example Robotics", "Backend Engineer", JD, "https://jobs.example.test/1"
        )
        posting, _ = jobs.upsert(s, raw, origin="manual")
        app = get_or_create(s, posting.id)
        advance_through(s, app, status_path, by="nexusflow")
        return app.id


def test_both_sides_see_one_list() -> None:
    run_app = _pipeline_record(
        [AS.DISCOVERED, AS.SHORTLISTED, AS.PREPARING, AS.READY_FOR_REVIEW]
    )
    mine = tracker.create_application("Example Analytics", "Data Engineer", JD)

    listed = {a["id"]: a for a in tracker.list_applications()}
    assert set(listed) == {run_app, mine["id"]}
    assert listed[run_app]["status"] == "saved"
    assert listed[run_app]["pipeline_status"] == "READY_FOR_REVIEW"
    assert listed[run_app]["origin"] == "nexusflow"
    assert listed[mine["id"]]["origin"] == "tracker"
    with get_store().session() as s:
        rows = {a.id: a for a in s.scalars(select(CareerApplication))}
    assert rows[mine["id"]].status == AS.SHORTLISTED

    # Picking "saved" again in the tracker does not pull the run's record back.
    tracker.update_application(run_app, status="saved")
    assert tracker.get_application(run_app)["pipeline_status"] == "READY_FOR_REVIEW"


def test_applied_in_the_tracker_is_labelled_self_reported() -> None:
    app = tracker.create_application("Example Analytics", "Data Engineer", JD)
    tracker.update_application(app["id"], status="applied", note="portal ref 42")
    with get_store().session() as s:
        row = s.get(CareerApplication, app["id"])
        assert row.status == AS.SUBMITTED
        entry = row.history[-1]
    assert entry["by"] == "user"
    assert entry["evidence"] == {"reference": "portal ref 42", "self_reported": True}
    events = tracker.get_application(app["id"])["events"]
    assert [e["status"] for e in events] == ["saved", "applied"]


def test_user_rules_on_the_shared_record() -> None:
    app_id = _pipeline_record([AS.DISCOVERED, AS.SHORTLISTED])
    with get_store().session() as s:
        app = s.get(CareerApplication, app_id)
        with pytest.raises(InvalidTransition):
            record_by_user(s, app, AS.APPROVED)  # the approval flow's step
        with pytest.raises(InvalidTransition):
            record_by_user(s, app, AS.SUBMITTED)  # no reference
        record_by_user(s, app, AS.SUBMITTED, evidence={"reference": "email 1"})
        record_by_user(s, app, AS.INTERVIEWING)
        record_by_user(s, app, AS.SHORTLISTED, note="marked by mistake")
        record_by_user(s, app, AS.SUBMITTED)  # already evidenced earlier
        record_by_user(s, app, AS.OFFER)
        record_by_user(s, app, AS.HIRED)
        assert app.status == AS.HIRED


def test_old_tracker_file_is_imported_once(isolated: Path) -> None:
    isolated.mkdir(parents=True, exist_ok=True)
    legacy = [
        {
            "id": "legacyshop01", "key": "example-shop_backend-engineer",
            "company": "Example Shop", "role": "Backend Engineer", "url": "",
            "jd_text": JD, "deadline": None, "status": "interview", "notes": "Call Tue",
            "fit": {"overall": 71.0, "verdict": "Good fit", "ats_score": 80.0,
                    "gaps": [], "strengths": ["Python"]},
            "events": [
                {"status": "saved", "at": "2026-11-01T10:00:00+00:00", "note": "created"},
                {"status": "applied", "at": "2026-11-02T10:00:00+00:00", "note": ""},
                {"status": "interview", "at": "2026-11-09T10:00:00+00:00", "note": "screen"},
            ],
            "created": "2026-11-01T10:00:00+00:00", "updated": "2026-11-09T10:00:00+00:00",
        },
        {
            "id": "legacycloud1", "key": "example-cloud_sre", "company": "Example Cloud",
            "role": "SRE", "url": "https://jobs.example.test/sre", "jd_text": JD,
            "deadline": "2026-12-20", "status": "saved", "notes": "", "fit": None,
            "events": [{"status": "saved", "at": "2026-11-05T10:00:00+00:00", "note": "created"}],
            "created": "2026-11-05T10:00:00+00:00", "updated": "2026-11-05T10:00:00+00:00",
        },
        {"id": "broken", "status": "saved"},  # no company or role: skipped
    ]  # fmt: skip
    path = isolated / "applications.json"
    path.write_text(json.dumps(legacy), encoding="utf-8")

    apps = {a["id"]: a for a in tracker.list_applications()}
    assert set(apps) == {"legacyshop01", "legacycloud1"}
    assert not path.exists() and (isolated / "applications.json.migrated").exists()
    shop = apps["legacyshop01"]
    assert shop["status"] == "interview" and shop["origin"] == "import"
    assert [e["status"] for e in shop["events"]] == ["saved", "applied", "interview"]
    assert shop["notes"] == "Call Tue" and shop["fit"]["overall"] == 71.0
    assert apps["legacycloud1"]["deadline"] == "2026-12-20"
    with get_store().session() as s:
        row = s.get(CareerApplication, "legacyshop01")
        submitted = next(h for h in row.history if h["status"] == "SUBMITTED")
    assert submitted["evidence"]["self_reported"] is True
    # The follow-up and funnel logic reads the imported history.
    dash = tracker.dashboard()
    assert dash["funnel"][1] == {"stage": "Interview", "count": 1}

    # A second read does not import again.
    assert len(tracker.list_applications()) == 2


def test_demo_reset_keeps_your_own_and_run_records() -> None:
    run_app = _pipeline_record([AS.DISCOVERED, AS.SHORTLISTED])
    mine = tracker.create_application("Example Analytics", "Data Engineer", JD)
    tracker.create_application("Demo Co", "Analyst", JD, origin="demo")
    assert tracker.clear_applications() == 1
    assert {a["id"] for a in tracker.list_applications()} == {run_app, mine["id"]}


def test_an_older_database_file_gets_the_new_columns(tmp_path: Path) -> None:
    path = tmp_path / "old.db"
    con = sqlite3.connect(path)
    con.executescript(
        """
        CREATE TABLE cn_job_postings (id VARCHAR PRIMARY KEY);
        CREATE TABLE cn_applications (
            id VARCHAR PRIMARY KEY, job_id VARCHAR, resume_version_id VARCHAR,
            status VARCHAR, history JSON, created_at DATETIME, updated_at DATETIME);
        INSERT INTO cn_applications VALUES
            ('old1', 'j1', NULL, 'SHORTLISTED', '[]', '2026-12-01 10:00:00', '2026-12-01 10:00:00');
        """
    )
    con.commit()
    con.close()
    store = Store(path)
    try:
        cols = {
            r[1]
            for r in sqlite3.connect(path).execute("PRAGMA table_info(cn_applications)")
        }
        assert {"origin", "key", "notes", "deadline", "fit"} <= cols
        with store.session() as s:
            row = s.get(CareerApplication, "old1")
            assert row.origin == "nexusflow" and row.notes == "" and row.fit is None
    finally:
        store.close()
