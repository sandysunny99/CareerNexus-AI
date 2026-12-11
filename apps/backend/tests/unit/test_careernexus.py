"""CareerNexus: NexusFlow engine, Job Radar, matching, evidence-backed resumes.

All data is synthetic (tests/fixtures/careernexus); no network calls.
"""

from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import select

from app.careernexus import approvals, jobs, ledger
from app.careernexus.job_sources import (
    board_url,
    html_to_text,
    parse_ashby,
    parse_greenhouse,
    parse_lever,
)
from app.careernexus.matching import eligibility
from app.careernexus.models import (
    AgentTask,
    ApprovalRequest,
    CareerApplication,
    JobPosting,
    ResumeVersion,
    ToolExecution,
    utcnow,
)
from app.careernexus.profile import load_profile
from app.careernexus.resume_prep import prepare_resume, validate_resume
from app.careernexus.state import (
    ApplicationStatus,
    InvalidTransition,
    RunStatus,
    TaskStatus,
    check_application_transition,
)
from app.careernexus.store import Store
from app.careernexus.supervisor import Blocked, Supervisor, TaskSpec, Workflow
from app.careernexus.workflow import make_supervisor
from tests.careernexus_helpers import (
    ALL_SOURCES,
    board_transport,
    client_factory,
    load_fixture,
    write_profile,
)


@pytest.fixture(autouse=True)
def isolated_custom_data(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SKILLBRIDGE_DATA_DIR", str(tmp_path / "custom"))
    monkeypatch.setenv("SKILLBRIDGE_AI", "off")


@pytest.fixture
def store(tmp_path: Path) -> Store:
    s = Store(tmp_path / "cn.db")
    yield s
    s.close()


def _sup(
    store: Store, calls: list[str] | None = None, fail: set[str] | None = None
) -> Supervisor:
    transport = board_transport(calls if calls is not None else [], fail)
    return make_supervisor(
        store, backoff_base_s=0, http_client_factory=client_factory(transport)
    )


# ------------------------------------------------------------------ adapters


def test_adapters_parse_the_three_board_shapes() -> None:
    gh = parse_greenhouse(load_fixture("greenhouse_board.json"), "fallback")
    assert [j.source_job_id for j in gh] == ["4001001", "4001002"]
    assert gh[0].company == "Example Robotics"
    # Greenhouse content is entity-encoded HTML: it must come out as plain text.
    assert "<li>" not in gh[0].description and "&lt;" not in gh[0].description
    assert "- Build REST APIs with Python and FastAPI" in gh[0].description
    assert gh[0].remote == "yes" and gh[1].remote == "unknown"

    lever = parse_lever(load_fixture("lever_postings.json"), "Example Analytics")
    assert lever[0].title == "Data Engineer"
    assert "Airflow or a similar scheduler" in lever[0].description  # lists kept
    assert lever[0].posted_at is not None and lever[0].remote == "yes"

    ashby = parse_ashby(load_fixture("ashby_board.json"), "Example Cloud")
    assert [j.title for j in ashby] == ["Platform Engineer"]  # unlisted job dropped
    assert ashby[0].apply_url.endswith("/application")


def test_board_urls_and_rejected_board_names() -> None:
    assert board_url("lever", "acme", "eu").startswith(
        "https://api.eu.lever.co/v0/postings/acme"
    )
    assert "content=true" in board_url("greenhouse", "acme")
    with pytest.raises(ValueError):
        board_url("greenhouse", "../etc")
    with pytest.raises(ValueError):
        board_url("workday", "acme")


def test_html_to_text_keeps_structure() -> None:
    assert (
        html_to_text("<p>One</p><ul><li>A</li><li>B&amp;C</li></ul>")
        == "One\n\n- A\n\n- B&C"
    )


# ------------------------------------------------------------------ verification and dedup


def test_canonical_url_strips_tracking_but_keeps_job_ids() -> None:
    url = "HTTPS://Boards.Example.test/jobs/1/?utm_source=x&gh_jid=42&ref=y#apply"
    assert jobs.canonical_url(url) == "https://boards.example.test/jobs/1?gh_jid=42"
    assert jobs.canonical_url("not a url") is None


def test_verification_rejects_scams_and_plain_http() -> None:
    lever = parse_lever(load_fixture("lever_postings.json"), "Example Analytics")
    status, notes = jobs.verify(lever[1], now=utcnow())
    assert status == "rejected"
    assert any("pay" in n for n in notes) and any("chat apps" in n for n in notes)

    good = parse_greenhouse(load_fixture("greenhouse_board.json"), "x")[0]
    assert jobs.verify(good, now=good.posted_at + timedelta(days=3))[0] == "verified"
    # Board APIs list open roles only: age is noted, not flagged.
    status, notes = jobs.verify(good, now=good.posted_at + timedelta(days=90))
    assert status == "verified" and any(
        n.startswith("Info: Listed for more") for n in notes
    )
    good.description = "Too short."
    assert jobs.verify(good, now=good.posted_at + timedelta(days=3))[0] == "flagged"
    good.apply_url = "http://job-boards.greenhouse.io/x/jobs/1"
    assert jobs.verify(good)[0] == "rejected"


def test_dedup_by_source_id_and_canonical_url_similarity_only_flags(
    store: Store,
) -> None:
    gh = parse_greenhouse(load_fixture("greenhouse_board.json"), "x")
    with store.session() as s:
        first, outcome = jobs.upsert(s, gh[0], origin="live")
        assert outcome == "created"
        again, outcome = jobs.upsert(s, gh[0], origin="live")
        assert (again.id, outcome) == (first.id, "updated")
        # Same posting reached through a tracking link under another id: same job.
        copy = parse_greenhouse(load_fixture("greenhouse_board.json"), "x")[0]
        copy.source_job_id = "999"
        copy.url = "https://job-boards.greenhouse.io/examplerobotics/jobs/4001001?utm_campaign=z"
        dup, outcome = jobs.upsert(s, copy, origin="live")
        assert (dup.id, outcome) == (first.id, "duplicate_url")
        # Near-identical text on a different URL is stored and only flagged.
        near = parse_greenhouse(load_fixture("greenhouse_board.json"), "x")[0]
        near.source_job_id, near.url = (
            "1000",
            "https://job-boards.greenhouse.io/examplerobotics/jobs/1000",
        )
        near.apply_url = near.url
        near.description += " Apply today."
        flagged, outcome = jobs.upsert(s, near, origin="live")
        assert outcome == "created" and flagged.id != first.id
        assert flagged.possible_duplicate_of == first.id
        assert s.scalar(select(JobPosting).where(JobPosting.id == first.id)) is not None


def test_manual_import_is_user_provided_not_verified(store: Store) -> None:
    raw = jobs.manual_job("Example Co", "Engineer", "Python work. " * 30)
    with store.session() as s:
        posting, _ = jobs.upsert(s, raw, origin="manual")
        assert posting.verification == "user_provided" and posting.origin == "manual"


# ------------------------------------------------------------------ matching


def test_eligibility_is_three_way() -> None:
    ok = {"gate": "eligibility", "status": "pass", "detail": ""}
    assert eligibility([ok])[0] == "eligible"
    assert (
        eligibility([ok, {"gate": "language", "status": "flag", "detail": "x"}])[0]
        == "unknown"
    )
    assert (
        eligibility([ok, {"gate": "location", "status": "unknown", "detail": "x"}])[0]
        == "unknown"
    )
    assert (
        eligibility([{"gate": "eligibility", "status": "fail", "detail": "x"}])[0]
        == "ineligible"
    )


# ------------------------------------------------------------------ resume


def _profile() -> Any:
    write_profile()
    profile = load_profile()
    assert profile is not None
    return profile


def test_prepared_resume_uses_only_profile_lines_and_validates() -> None:
    profile = _profile()
    jd = parse_greenhouse(load_fixture("greenhouse_board.json"), "x")[0]
    draft = prepare_resume(profile, jd.description)
    evidence_text = {ev.text for ev in profile.evidence}
    for claim in draft["claims"]:
        assert claim["evidence_ids"], claim
        if claim["kind"] == "line":
            assert claim["text"] in evidence_text
    # Most relevant bullet first within the role.
    body = draft["content"]
    assert body.index("FastAPI serving 40") < body.index("Mentored 3 junior")
    report = validate_resume(body, draft["claims"], profile, jd.description)
    assert report["valid"], report["errors"]
    assert "FastAPI" in draft["matched_skills"]


@pytest.mark.parametrize(
    ("mutate", "expected"),
    [
        (lambda c: c.replace("40 internal teams", "400 internal teams"), "400"),
        (lambda c: c + "Led Kubernetes migration at Example Bank\n", "no evidence"),
        (lambda c: c + "## Skills\nKubernetes\n", "Kubernetes"),
        (
            lambda c: c.replace(
                "Backend engineer\n", "Backend engineer at [Company Name]\n"
            ),
            "placeholder",
        ),
    ],
)
def test_validator_catches_invented_content(mutate: Any, expected: str) -> None:
    profile = _profile()
    jd = "Backend role. Python, FastAPI, Kubernetes, AWS."
    draft = prepare_resume(profile, jd)
    report = validate_resume(mutate(draft["content"]), draft["claims"], profile, jd)
    assert not report["valid"]
    assert any(expected in e for e in report["errors"]), report["errors"]


def test_validator_rejects_claims_with_foreign_evidence() -> None:
    profile = _profile()
    draft = prepare_resume(profile, "Python")
    claims = [dict(c) for c in draft["claims"]]
    claims[0]["evidence_ids"] = ["deadbeefdeadbeef"]
    assert not validate_resume(draft["content"], claims, profile, "Python")["valid"]


# ------------------------------------------------------------------ state machines


def test_application_status_rules() -> None:
    A = ApplicationStatus
    with pytest.raises(InvalidTransition):
        check_application_transition(A.DISCOVERED, A.SUBMITTED, {"reference": "x"})
    with pytest.raises(InvalidTransition):  # no evidence, no SUBMITTED
        check_application_transition(A.APPROVED, A.SUBMITTED, None)
    check_application_transition(
        A.APPROVED, A.SUBMITTED, {"reference": "confirmation-email-1"}
    )
    check_application_transition(A.SUBMITTING, A.SUBMISSION_UNKNOWN, None)


# ------------------------------------------------------------------ approvals and ledger


def _binding(**over: Any) -> dict[str, Any]:
    base = {
        "action": "approve_application_package", "job_id": "j1", "employer": "Example Co",
        "destination": "https://jobs.example.test/1", "resume_version_id": "rv1",
        "resume_content_hash": "h1", "answers": {}, "attachments": ["resume_version:rv1"],
    }  # fmt: skip
    return {**base, **over}


def test_approval_is_bound_to_payload_single_use_and_expires(store: Store) -> None:
    with store.session() as s:
        a = approvals.create(s, _binding())
        with pytest.raises(approvals.ApprovalError):
            approvals.decide(s, a.id, True, "0" * 64)  # hash of something else
        approvals.decide(s, a.id, True, a.payload_hash)
        with pytest.raises(approvals.ApprovalError):  # changed destination
            approvals.consume(
                s, a.id, _binding(destination="https://evil.example.test")
            )
        approvals.consume(s, a.id, _binding())
        with pytest.raises(approvals.ApprovalError):  # second use
            approvals.consume(s, a.id, _binding())
        old = approvals.create(s, _binding(job_id="j2"), ttl=timedelta(seconds=-1))
        with pytest.raises(approvals.ApprovalError, match="expired"):
            approvals.decide(s, old.id, True, old.payload_hash)


def test_ledger_never_repeats_an_action_after_a_crash(store: Store) -> None:
    calls: list[int] = []

    def act() -> dict[str, Any]:
        calls.append(1)
        return {"ok": True}

    assert ledger.execute_once(store, "demo", "k1", {"a": 1}, act) == {"ok": True}
    assert ledger.execute_once(store, "demo", "k1", {"a": 1}, act) == {"ok": True}
    assert len(calls) == 1  # replayed from the ledger

    # Simulate a crash after STARTED was committed but before the result.
    with store.session() as s:
        s.add(ToolExecution(tool="demo", idempotency_key="k2", request_hash=ledger.request_hash({}),
                            status="STARTED"))  # fmt: skip
    with pytest.raises(ledger.OutcomeUnknown):
        ledger.execute_once(store, "demo", "k2", {}, act)
    assert len(calls) == 1
    with store.session() as s:
        row = s.scalar(
            select(ToolExecution).where(ToolExecution.idempotency_key == "k2")
        )
        assert row.status == "UNKNOWN"

    def boom() -> dict[str, Any]:
        raise ConnectionError("reset")

    with pytest.raises(
        ledger.OutcomeUnknown
    ):  # an uncertain error is unknown, not failed
        ledger.execute_once(store, "demo", "k3", {}, boom)
    with pytest.raises(ValueError):
        ledger.execute_once(store, "demo", "k1", {"a": 2}, act)


# ------------------------------------------------------------------ supervisor engine


def test_engine_retries_with_backoff_then_fails(store: Store) -> None:
    attempts: list[int] = []

    def flaky(ctx: Any) -> dict[str, Any]:
        attempts.append(1)
        if len(attempts) < 3:
            raise RuntimeError("temporary")
        return {"ok": True}

    def always(ctx: Any) -> dict[str, Any]:
        raise RuntimeError("broken")

    wf = Workflow(
        "t", [TaskSpec("a", flaky, None, 5, 2), TaskSpec("b", always, None, 5, 1)]
    )
    sup = Supervisor(store, {"t": wf}, backoff_base_s=0)
    run_id = sup.start_run("t", "goal", {})
    assert sup.execute(run_id) == RunStatus.FAILED
    run = sup.get_run(run_id)
    assert [t["status"] for t in run["tasks"]] == ["COMPLETED", "FAILED"]
    assert run["tasks"][0]["attempts"] == 3 and run["tasks"][1]["attempts"] == 2
    types = [e["type"] for e in sup.events(run_id)]
    assert types.count("task_retrying") == 3 and types[-1] == "run_failed"
    # A failed run can be resumed; the completed task is not run again.
    sup.resume(run_id)
    sup.execute(run_id)
    assert len(attempts) == 3


def test_engine_times_out_a_slow_task(store: Store) -> None:
    import time

    def slow(ctx: Any) -> dict[str, Any]:
        time.sleep(0.5)
        return {}

    sup = Supervisor(store, {"t": Workflow("t", [TaskSpec("s", slow, None, 0.05, 0)])})
    run_id = sup.start_run("t", "", {})
    assert sup.execute(run_id) == RunStatus.FAILED
    assert "timed out" in sup.get_run(run_id)["tasks"][0]["error"]


def test_engine_resumes_from_checkpoint_after_a_crash(store: Store) -> None:
    runs: list[str] = []

    def step(name: str) -> Any:
        def handler(ctx: Any) -> dict[str, Any]:
            runs.append(name)
            return {"summary": {"name": name}}

        return handler

    wf = Workflow("t", [TaskSpec(n, step(n), None, 5, 0) for n in ("a", "b", "c")])
    sup = Supervisor(store, {"t": wf})
    run_id = sup.start_run("t", "", {})
    # Pretend a worker completed "a", started "b" and died holding a stale lease.
    sup._claim(run_id)
    with store.session() as s:
        t = {
            x.name: x
            for x in s.scalars(select(AgentTask).where(AgentTask.run_id == run_id))
        }
        t["a"].status, t["a"].result = TaskStatus.COMPLETED, {"summary": {}}
        t["b"].status = TaskStatus.RUNNING
        from app.careernexus.models import AgentRun

        s.get(AgentRun, run_id).lease_until = utcnow() - timedelta(seconds=1)
    other = Supervisor(store, {"t": wf})
    assert other.execute(run_id) == RunStatus.COMPLETED
    assert runs == ["b", "c"]  # "a" came from the checkpoint
    events = other.events(run_id)
    assert any(
        e["type"] == "task_started" and e["payload"]["recovered"] for e in events
    )


def test_engine_lease_blocks_a_second_worker(store: Store) -> None:
    wf = Workflow("t", [TaskSpec("a", lambda ctx: {}, None, 5, 0)])
    first, second = Supervisor(store, {"t": wf}), Supervisor(store, {"t": wf})
    run_id = first.start_run("t", "", {})
    assert first._claim(run_id)
    assert second.execute(run_id) == RunStatus.RUNNING  # did not run it
    assert second.get_run(run_id)["tasks"][0]["attempts"] == 0


def test_cancel_before_execution(store: Store) -> None:
    wf = Workflow("t", [TaskSpec("a", lambda ctx: {}, None, 5, 0)])
    sup = Supervisor(store, {"t": wf})
    run_id = sup.start_run("t", "", {})
    assert sup.cancel(run_id) == RunStatus.CANCELLED
    assert sup.execute(run_id) == RunStatus.CANCELLED
    assert sup.get_run(run_id)["tasks"][0]["status"] == "CANCELLED"


def test_blocked_task_waits_for_the_user(store: Store) -> None:
    def blocked(ctx: Any) -> dict[str, Any]:
        raise Blocked("needs input")

    sup = Supervisor(store, {"t": Workflow("t", [TaskSpec("a", blocked, None, 5, 3)])})
    run_id = sup.start_run("t", "", {})
    assert sup.execute(run_id) == RunStatus.BLOCKED
    run = sup.get_run(run_id)
    assert run["tasks"][0]["attempts"] == 1  # never retried automatically
    assert run["state"]["errors"][0]["error"] == "needs input"


# ------------------------------------------------------------------ the vertical slice


def test_discover_and_prepare_end_to_end(store: Store) -> None:
    write_profile()
    calls: list[str] = []
    sup = _sup(store, calls)
    run_id = sup.start_run(
        "discover_and_prepare", "Backend job", {"sources": ALL_SOURCES}
    )
    assert sup.execute(run_id) == RunStatus.WAITING_APPROVAL
    assert len(calls) == 3  # one request per board

    run = sup.get_run(run_id)
    state = run["state"]
    for key in ("run_id", "profile_id", "workflow_type", "user_goal", "profile_version",
                "preferences_version", "task_graph", "current_stage", "agent_results",
                "evidence_references", "artifact_references", "pending_approvals",
                "allowed_tools", "remaining_budget", "execution_deadline", "errors",
                "checkpoint_reference", "status"):  # fmt: skip
        assert key in state
    assert state["remaining_budget"]["http_requests"] == 7
    assert state["checkpoint_reference"] == 7  # seven tasks checkpointed
    results = {t["name"]: t["result"] for t in run["tasks"]}
    assert results["verify_dedupe"]["summary"]["rejected"] == 1  # the scam posting
    matches = {m["title"]: m for m in results["match"]["matches"]}
    assert matches["Platform Engineer"]["eligibility"] == "ineligible"  # citizenship
    selected = results["select_opportunity"]["selected"]
    assert selected["title"] == "Backend Engineer (Python)"

    with store.session() as s:
        rv = s.get(ResumeVersion, results["prepare_resume"]["resume_version_id"])
        assert rv.status == "valid" and rv.claims
        app = s.scalar(select(CareerApplication))
        assert app.status == ApplicationStatus.READY_FOR_REVIEW
        approval = s.scalar(select(ApprovalRequest))
        assert approval.binding["destination"].startswith(
            "https://job-boards.greenhouse.io/"
        )
        assert approval.binding["resume_content_hash"] == rv.content_hash
        approval_id, payload_hash = approval.id, approval.payload_hash
    assert state["pending_approvals"] == [approval_id]

    with store.session() as s:
        approvals.decide(s, approval_id, True, payload_hash)
    sup.resume(run_id)
    assert sup.execute(run_id) == RunStatus.COMPLETED
    assert len(calls) == 3  # resuming did not fetch the boards again
    with store.session() as s:
        app = s.scalar(select(CareerApplication))
        assert app.status == ApplicationStatus.APPROVED  # approved, not submitted
        assert s.get(ApprovalRequest, approval_id).status == approvals.CONSUMED
    assert sup.get_run(run_id)["state"]["pending_approvals"] == []

    # A second run does not prepare the same job again or move its record back.
    again = sup.start_run("discover_and_prepare", "Again", {"sources": ALL_SOURCES})
    assert sup.execute(again) == RunStatus.WAITING_APPROVAL
    sel = {t["name"]: t["result"] for t in sup.get_run(again)["tasks"]}[
        "select_opportunity"
    ]
    assert sel["selected"]["title"] == "Data Engineer"
    assert sel["already_in_progress"][0]["status"] == ApplicationStatus.APPROVED
    with store.session() as s:
        statuses = {a.status for a in s.scalars(select(CareerApplication))}
        assert statuses == {
            ApplicationStatus.APPROVED,
            ApplicationStatus.READY_FOR_REVIEW,
        }


def test_slice_blocks_without_a_profile(store: Store) -> None:
    sup = _sup(store)
    run_id = sup.start_run("discover_and_prepare", "", {"sources": ALL_SOURCES})
    assert sup.execute(run_id) == RunStatus.BLOCKED
    assert "profile" in sup.get_run(run_id)["tasks"][0]["error"]


def test_slice_retries_when_every_board_fails(store: Store) -> None:
    write_profile()
    calls: list[str] = []
    sup = _sup(store, calls, fail={"boards-api.greenhouse.io"})
    run_id = sup.start_run("discover_and_prepare", "", {"sources": ALL_SOURCES[:1]})
    assert sup.execute(run_id) == RunStatus.FAILED
    task = sup.get_run(run_id)["tasks"][1]
    assert task["name"] == "discover_jobs" and task["attempts"] == 3
    assert len(calls) == 3


def test_slice_with_no_eligible_job_completes_without_a_resume(store: Store) -> None:
    write_profile()
    sup = _sup(store)
    run_id = sup.start_run(
        "discover_and_prepare", "", {"sources": [ALL_SOURCES[2]], "min_fit_score": 0}
    )
    assert sup.execute(run_id) == RunStatus.COMPLETED
    tasks = {t["name"]: t["result"] for t in sup.get_run(run_id)["tasks"]}
    assert tasks["select_opportunity"]["selected"] is None
    assert tasks["prepare_resume"]["skipped"] is True
    with store.session() as s:
        assert s.scalar(select(ResumeVersion)) is None


# ------------------------------------------------------------------ scheduler


def test_scheduler_lease_allows_one_process(store: Store) -> None:
    from app.careernexus import scheduler

    assert scheduler.acquire_lease(store, "one")
    assert not scheduler.acquire_lease(store, "two")
    assert scheduler.acquire_lease(store, "one")  # renew
    scheduler.release_lease(store, "one")
    assert scheduler.acquire_lease(store, "two")
    with pytest.raises(ValueError):
        scheduler.create_schedule(store, "x", "discover_and_prepare", {}, 10)


def test_scheduled_fire_starts_a_run(store: Store) -> None:
    from app.careernexus import scheduler

    write_profile()
    sup = _sup(store)
    row = scheduler.create_schedule(store, "Radar", "discover_and_prepare",
                                    {"sources": ALL_SOURCES}, 60)  # fmt: skip
    ns = scheduler.NexusScheduler(store, sup)
    assert scheduler.acquire_lease(store, ns.owner)
    run_id = ns.fire(row["id"])
    assert run_id and sup.get_run(run_id)["status"] == RunStatus.WAITING_APPROVAL
    blocked = scheduler.NexusScheduler(store, sup)  # second process: no lease
    assert blocked.start() is False and blocked.fire(row["id"]) is None
    ns.stop()


def test_scheduler_is_off_unless_enabled(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.careernexus import runtime

    monkeypatch.delenv("CAREERNEXUS_SCHEDULER", raising=False)
    assert runtime.start_scheduler() is False
