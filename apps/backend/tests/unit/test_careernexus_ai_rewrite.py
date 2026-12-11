"""CareerNexus AI rewording: checked line by line, capped and costed.

The model call is replaced by a fake; no network calls. Synthetic data only.
"""

import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from sqlalchemy import select

from app.careernexus import ai_rewrite
from app.careernexus.models import LlmUsage, ResumeVersion
from app.careernexus.profile import load_profile
from app.careernexus.resume_prep import prepare_resume, validate_resume
from app.careernexus.state import RunStatus
from app.careernexus.store import Store
from app.careernexus.workflow import make_supervisor
from tests.careernexus_helpers import (
    ALL_SOURCES,
    board_transport,
    client_factory,
    write_profile,
)

JD = "Backend engineer. Python, FastAPI, Docker, AWS, PostgreSQL."
REWORDS = {
    # Faithful: same numbers, tools and skills.
    "Built REST APIs in Python and FastAPI serving 40 internal teams": (
        "Designed and built REST APIs in Python and FastAPI used by 40 internal teams"
    ),
    # Invents a tool and changes a number: must be rejected.
    "Moved 12 services to Docker on AWS, cutting deploy time by 30%": (
        "Migrated 12 services to Kubernetes on AWS, cutting deploy time by 45%"
    ),
}


@pytest.fixture(autouse=True)
def ai_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SKILLBRIDGE_DATA_DIR", str(tmp_path / "custom"))
    monkeypatch.setenv("SKILLBRIDGE_AI", "on")
    monkeypatch.setenv("LLM_PROVIDER", "groq")
    monkeypatch.setenv("LLM_MODEL", "openai/gpt-oss-20b")
    monkeypatch.setenv("LLM_API_KEY", "test-key-not-real")
    monkeypatch.delenv("CAREERNEXUS_AI_RUN_MAX_USD", raising=False)
    monkeypatch.delenv("CAREERNEXUS_AI_DAILY_MAX_USD", raising=False)
    ai_rewrite.sb_ai._file_env.cache_clear()
    monkeypatch.setattr(ai_rewrite.sb_ai, "_file_env", lambda: {})


@pytest.fixture
def store(tmp_path: Path) -> Store:
    s = Store(tmp_path / "cn.db")
    yield s
    s.close()


class FakeModel:
    def __init__(self, fail: bool = False) -> None:
        self.calls: list[list[dict[str, str]]] = []
        self.fail = fail

    async def __call__(self, cfg: Any, messages: list[dict[str, str]]) -> Any:
        self.calls.append(messages)
        if self.fail:
            raise RuntimeError("upstream 500 for key test-key-not-real")
        sent = json.loads(
            messages[1]["content"].split("<bullets>\n", 1)[1].split("\n</bullets>")[0]
        )
        out = [{"id": b["id"], "text": REWORDS.get(b["text"], b["text"])} for b in sent]
        return SimpleNamespace(
            choices=[
                SimpleNamespace(
                    message=SimpleNamespace(content=json.dumps({"bullets": out}))
                )
            ],
            usage=SimpleNamespace(prompt_tokens=600, completion_tokens=250),
        )


@pytest.fixture
def fake(monkeypatch: pytest.MonkeyPatch) -> FakeModel:
    model = FakeModel()
    monkeypatch.setattr(ai_rewrite, "_call_model", model)
    return model


def _draft() -> tuple[Any, dict[str, Any]]:
    write_profile()
    profile = load_profile()
    assert profile is not None
    return profile, prepare_resume(profile, JD)


def test_faithful_rewording_is_applied_and_invented_facts_are_rejected(
    store: Store, fake: FakeModel
) -> None:
    profile, draft = _draft()
    new, report = ai_rewrite.rewrite_draft(
        store, "run1", draft, profile, "Backend Engineer"
    )

    assert report["status"] == "applied" and report["accepted"] == 1
    assert "used by 40 internal teams" in new["content"]
    assert "serving 40 internal teams" not in new["content"]
    assert "Kubernetes" not in new["content"] and "45%" not in new["content"]
    [rejected] = report["rejected"]
    assert "adds the skill Kubernetes" in rejected["problems"]
    assert "adds a number" in rejected["problems"]
    assert new["content_hash"] != draft["content_hash"]

    rewrite = next(c for c in new["claims"] if c["kind"] == "rewrite")
    assert rewrite["source_text"].startswith("- Built REST APIs")
    assert rewrite["text"].startswith("- Designed and built")
    report_v = validate_resume(new["content"], new["claims"], profile, JD)
    assert report_v["valid"], report_v["errors"]

    # Only bullets went out: no name, email or header lines.
    sent = json.dumps(fake.calls)
    for private in ("Alex Example", "alex@example.com", "Example Logistics"):
        assert private not in sent

    # Tokens and cost are recorded from LiteLLM's price list.
    assert report["prompt_tokens"] == 600 and report["completion_tokens"] == 250
    assert report["price_known"] and report["cost_usd"] > 0
    with store.session() as s:
        row = s.scalar(select(LlmUsage))
        assert row.status == "ok" and row.cost_usd == report["cost_usd"]
    usage = ai_rewrite.usage_summary(store)
    assert usage["calls_30d"] == 1 and usage["last_24h_usd"] == pytest.approx(
        report["cost_usd"], abs=1e-6
    )


def test_validator_rejects_a_tampered_rewrite(store: Store, fake: FakeModel) -> None:
    profile, draft = _draft()
    new, _ = ai_rewrite.rewrite_draft(store, "run1", draft, profile, "Backend")
    claims = [dict(c) for c in new["claims"]]
    rw = next(c for c in claims if c["kind"] == "rewrite")
    bad = rw["text"].replace("40", "400") + " using Kubernetes"
    content = new["content"].replace(rw["text"], bad)
    rw["text"] = bad
    report = validate_resume(content, claims, profile, JD)
    assert not report["valid"]
    assert any("Reworded claim" in e and "adds a number" in e for e in report["errors"])


def test_a_run_calls_the_model_at_most_once(store: Store, fake: FakeModel) -> None:
    profile, draft = _draft()
    ai_rewrite.rewrite_draft(store, "run1", draft, profile, "Backend")
    again, report = ai_rewrite.rewrite_draft(store, "run1", draft, profile, "Backend")
    assert report["status"] == "skipped" and "already" in report["reason"]
    assert again is draft and len(fake.calls) == 1


@pytest.mark.parametrize(
    ("env", "value", "reason"),
    [
        ("CAREERNEXUS_AI_DAILY_MAX_USD", "0", "Daily AI budget"),
        ("CAREERNEXUS_AI_RUN_MAX_USD", "0.0000001", "per-run cap"),
        ("SKILLBRIDGE_AI", "off", "No AI model"),
    ],
)
def test_caps_and_settings_stop_the_call(
    store: Store, fake: FakeModel, monkeypatch: pytest.MonkeyPatch,
    env: str, value: str, reason: str,
) -> None:  # fmt: skip
    monkeypatch.setenv(env, value)
    profile, draft = _draft()
    new, report = ai_rewrite.rewrite_draft(store, "run1", draft, profile, "Backend")
    assert report["status"] == "skipped" and reason in report["reason"]
    assert new is draft and fake.calls == []
    with store.session() as s:
        assert s.scalar(select(LlmUsage)) is None


def test_a_failed_call_keeps_the_deterministic_draft(
    store: Store, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(ai_rewrite, "_call_model", FakeModel(fail=True))
    profile, draft = _draft()
    new, report = ai_rewrite.rewrite_draft(store, "run1", draft, profile, "Backend")
    assert report["status"] == "failed" and new is draft
    assert "test-key-not-real" not in json.dumps(report)
    with store.session() as s:
        assert s.scalar(select(LlmUsage)).status == "failed"


def _run(
    store: Store, run_input: dict[str, Any]
) -> tuple[dict[str, Any], ResumeVersion]:
    write_profile()
    sup = make_supervisor(
        store, backoff_base_s=0,
        http_client_factory=client_factory(board_transport([])),
    )  # fmt: skip
    run_id = sup.start_run(
        "discover_and_prepare", "Backend", {"sources": ALL_SOURCES, **run_input}
    )
    assert sup.execute(run_id) == RunStatus.WAITING_APPROVAL
    run = sup.get_run(run_id)
    prep = {t["name"]: t["result"] for t in run["tasks"]}["prepare_resume"]
    with store.session() as s:
        rv = s.get(ResumeVersion, prep["resume_version_id"])
        s.expunge(rv)
    return prep, rv


def test_workflow_rewords_only_when_the_run_asks(store: Store, fake: FakeModel) -> None:
    prep, rv = _run(store, {})
    assert fake.calls == [] and "ai_rewrite" not in rv.validation
    assert "ai" not in prep["summary"]


def test_workflow_applies_checked_rewording(store: Store, fake: FakeModel) -> None:
    prep, rv = _run(store, {"ai_rewrite": True})
    assert len(fake.calls) == 1
    assert rv.status == "valid", rv.validation.get("errors")
    assert rv.validation["ai_rewrite"]["status"] == "applied"
    assert prep["summary"]["ai"]["status"] == "applied"
    assert prep["summary"]["ai"]["cost_usd"] > 0
    assert any(c["kind"] == "rewrite" for c in rv.claims)


def test_workflow_respects_a_zero_call_budget(store: Store, fake: FakeModel) -> None:
    prep, rv = _run(store, {"ai_rewrite": True, "max_llm_calls": 0})
    assert fake.calls == []
    assert rv.validation["ai_rewrite"]["status"] == "skipped"
    assert "budget" in rv.validation["ai_rewrite"]["reason"]
