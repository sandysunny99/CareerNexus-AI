"""CareerNexus API end to end over httpx ASGI, with synthetic boards (no network)."""

from collections.abc import AsyncIterator, Iterator
from pathlib import Path
from typing import Any

import pytest
from httpx import ASGITransport, AsyncClient

from app.careernexus import runtime
from app.careernexus.store import Store, set_store
from app.careernexus.workflow import make_supervisor
from app.main import app
from tests.careernexus_helpers import (
    ALL_SOURCES,
    board_transport,
    client_factory,
    write_profile,
)


@pytest.fixture
def calls() -> list[str]:
    return []


@pytest.fixture(autouse=True)
def isolated(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, calls: list[str]
) -> Iterator[None]:
    monkeypatch.setenv("SKILLBRIDGE_DATA_DIR", str(tmp_path / "custom"))
    monkeypatch.setenv("SKILLBRIDGE_AI", "off")
    store = Store(tmp_path / "cn.db")
    set_store(store)
    runtime.reset(
        make_supervisor(
            store,
            backoff_base_s=0,
            http_client_factory=client_factory(board_transport(calls)),
        )  # fmt: skip
    )
    yield
    runtime.reset()
    set_store(None)


@pytest.fixture
async def client() -> AsyncIterator[AsyncClient]:
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as c:
        yield c


async def test_run_approve_and_record_submission(
    client: AsyncClient, calls: list[str]
) -> None:
    write_profile()
    resp = await client.post(
        "/api/v1/agents/runs",
        json={"user_goal": "Backend role", "sources": ALL_SOURCES, "wait": True},
    )
    assert resp.status_code == 200, resp.text
    run = resp.json()
    assert run["status"] == "WAITING_APPROVAL"
    run_id = run["id"]

    events = await client.get(
        f"/api/v1/agents/runs/{run_id}/events", params={"follow": "false"}
    )
    assert events.headers["content-type"].startswith("text/event-stream")
    assert (
        "event: task_completed" in events.text
        and "event: run_waiting_approval" in events.text
    )
    # Resuming the stream from a cursor replays only later events.
    last_id = int(events.text.split("id: ")[-1].split("\n")[0])
    tail = await client.get(
        f"/api/v1/agents/runs/{run_id}/events",
        params={"follow": "false"}, headers={"Last-Event-ID": str(last_id)},
    )  # fmt: skip
    assert "event: task_completed" not in tail.text

    pending = (
        await client.get("/api/v1/approvals", params={"status": "pending"})
    ).json()
    approval = pending["approvals"][0]
    rv_id = approval["binding"]["resume_version_id"]
    rv = (await client.get(f"/api/v1/career/resume-versions/{rv_id}")).json()
    assert rv["status"] == "valid" and rv["claims"]

    bad = await client.post(f"/api/v1/approvals/{approval['id']}/decision",
                            json={"approve": True, "payload_hash": "0" * 64})  # fmt: skip
    assert bad.status_code == 409
    ok = await client.post(
        f"/api/v1/approvals/{approval['id']}/decision",
        params={"wait": "true"},
        json={"approve": True, "payload_hash": approval["payload_hash"]},
    )
    assert ok.status_code == 200
    run = (await client.get(f"/api/v1/agents/runs/{run_id}")).json()
    assert run["status"] == "COMPLETED"

    apps = (await client.get("/api/v1/career/applications")).json()["applications"]
    assert [a["status"] for a in apps] == ["APPROVED"]
    assert apps[0]["job_title"] == "Backend Engineer (Python)"
    assert apps[0]["company"] == "Example Robotics"
    app_id = apps[0]["id"]
    no_evidence = await client.post(f"/api/v1/career/applications/{app_id}/status",
                                    json={"status": "SUBMITTED"})  # fmt: skip
    assert no_evidence.status_code == 409
    done = await client.post(
        f"/api/v1/career/applications/{app_id}/status",
        json={
            "status": "SUBMITTED",
            "evidence": {"reference": "confirmation email 2026-12-11"},
        },
    )
    assert done.status_code == 200 and done.json()["status"] == "SUBMITTED"
    assert len(calls) == 3


async def test_job_radar_endpoints(client: AsyncClient) -> None:
    write_profile()
    imported = await client.post(
        "/api/v1/career/jobs/import",
        json={"company": "Example Co", "title": "Python Developer",
              "description": "We build APIs with Python, FastAPI and SQL on AWS. " * 8},
    )  # fmt: skip
    assert imported.status_code == 200
    job = imported.json()["job"]
    assert job["verification"] == "user_provided" and job["origin"] == "manual"
    match = (await client.post(f"/api/v1/career/jobs/{job['id']}/match")).json()
    assert match["eligibility"] in ("eligible", "unknown", "ineligible")
    assert match["ats_score"] > 0
    verify = (await client.post(f"/api/v1/career/jobs/{job['id']}/verify")).json()
    assert verify["verification"] == "user_provided"
    assert (await client.get("/api/v1/career/jobs/missing")).status_code == 404

    source = await client.post("/api/v1/career/job-sources",
                               json={"provider": "lever", "board": "example-analytics"})  # fmt: skip
    assert source.status_code == 200
    bad = await client.post("/api/v1/career/job-sources",
                            json={"provider": "lever", "board": "../x"})  # fmt: skip
    assert bad.status_code == 400

    status = (await client.get("/api/v1/integrations/status")).json()
    assert status["modes"]["core"]["available"] is True
    assert status["modes"]["connected"]["available"] is True
    assert status["submission"]["automated"] is False
    usage = status["ai_usage"]
    assert usage["calls_30d"] == 0 and usage["last_24h_usd"] == 0
    assert usage["run_max_usd"] > 0 and usage["daily_max_usd"] > 0


async def test_cancel_resume_and_schedules(client: AsyncClient) -> None:
    run = (
        await client.post(
            "/api/v1/agents/runs", json={"sources": ALL_SOURCES, "wait": True}
        )
    ).json()
    assert run["status"] == "BLOCKED"  # no profile yet
    write_profile()
    resumed = (await client.post(f"/api/v1/agents/runs/{run['id']}/resume",
                                 params={"wait": "true"})).json()  # fmt: skip
    assert resumed["status"] == "WAITING_APPROVAL"
    cancelled = (await client.post(f"/api/v1/agents/runs/{run['id']}/cancel")).json()
    assert cancelled["status"] == "CANCELLED"
    again = await client.post(f"/api/v1/agents/runs/{run['id']}/resume")
    assert again.status_code == 409

    too_often = await client.post("/api/v1/schedules",
                                  json={"name": "x", "interval_minutes": 5, "run": {}})  # fmt: skip
    assert too_often.status_code == 422
    sched = await client.post(
        "/api/v1/schedules",
        json={
            "name": "Daily radar",
            "interval_minutes": 1440,
            "run": {"sources": ALL_SOURCES},
        },
    )
    assert sched.status_code == 200
    listing = (await client.get("/api/v1/schedules")).json()
    assert listing["scheduler_active"] is False and len(listing["schedules"]) == 1


async def test_board_cards_list_the_kanban_read_only(
    client: AsyncClient, isolated_db: Any
) -> None:
    """The agents page reads the Kanban cards; the Kanban keeps its own table."""
    first = await isolated_db.create_application(
        job_id="job-a", resume_id="resume-a", status="saved",
        company="Example Shop", role="Platform Engineer", notes="private note",
    )  # fmt: skip
    second = await isolated_db.create_application(
        job_id="job-b", resume_id="resume-b", status="interview",
        company="Example Cloud", role="SRE",
    )  # fmt: skip
    await isolated_db.update_application(first["application_id"], {"notes": "edited"})

    resp = await client.get("/api/v1/career/board-cards")
    assert resp.status_code == 200
    cards = resp.json()["cards"]
    # Most recently changed first; only the fields the list shows.
    assert [c["application_id"] for c in cards] == [
        first["application_id"],
        second["application_id"],
    ]
    assert cards[0]["status"] == "saved" and cards[0]["role"] == "Platform Engineer"
    assert set(cards[0]) == {
        "application_id", "status", "company", "role", "applied_at", "updated_at",
    }  # fmt: skip
    # Reading the board creates nothing in the pipeline and moves no card.
    pipeline = (await client.get("/api/v1/career/applications")).json()
    assert pipeline["applications"] == []
    assert len(await isolated_db.list_applications()) == 2
