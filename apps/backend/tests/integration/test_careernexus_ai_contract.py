"""CareerNexus AI rewording through the real LiteLLM call path.

The provider's HTTP endpoint is mocked with respx, so the request LiteLLM
builds and the usage it parses are real; nothing leaves the machine.
Synthetic data only.
"""

import json
from pathlib import Path

import httpx
import pytest
import respx

from app.careernexus import ai_rewrite
from app.careernexus.profile import load_profile
from app.careernexus.resume_prep import prepare_resume, validate_resume
from app.careernexus.store import Store
from tests.careernexus_helpers import write_profile

GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"
JD = "Backend engineer. Python, FastAPI, Docker, AWS."


@pytest.fixture(autouse=True)
def env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import litellm

    monkeypatch.setenv("SKILLBRIDGE_DATA_DIR", str(tmp_path / "custom"))
    monkeypatch.setenv("SKILLBRIDGE_AI", "on")
    monkeypatch.setenv("LLM_PROVIDER", "groq")
    monkeypatch.setenv("LLM_MODEL", "openai/gpt-oss-20b")
    monkeypatch.setenv("LLM_API_KEY", "gsk_test_not_a_real_key_000000")
    monkeypatch.setattr(ai_rewrite.sb_ai, "_file_env", lambda: {})
    monkeypatch.setattr(litellm, "disable_aiohttp_transport", True, raising=False)
    try:
        litellm.in_memory_llm_clients_cache.flush_cache()
    except Exception:  # noqa: BLE001 - best-effort cache reset
        pass


@respx.mock
def test_rewrite_goes_through_litellm_and_records_real_usage(tmp_path: Path) -> None:
    import litellm

    write_profile()
    profile = load_profile()
    assert profile is not None
    draft = prepare_resume(profile, JD)
    sent: list[dict] = []

    def reply(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        sent.append(body)
        bullets = json.loads(
            body["messages"][1]["content"]
            .split("<bullets>\n", 1)[1]
            .split("\n</bullets>")[0]
        )
        out = [
            {"id": b["id"], "text": b["text"].replace("Mentored", "Coached")}
            for b in bullets
        ]
        return httpx.Response(200, json={
            "id": "chatcmpl-test", "object": "chat.completion", "created": 1700000000,
            "model": "openai/gpt-oss-20b", "service_tier": "on_demand",
            "choices": [{"index": 0, "finish_reason": "stop",
                         "message": {"role": "assistant",
                                     "content": json.dumps({"bullets": out})}}],
            "usage": {"prompt_tokens": 700, "completion_tokens": 300, "total_tokens": 1000},
        })  # fmt: skip

    route = respx.post(GROQ_URL).mock(side_effect=reply)
    store = Store(tmp_path / "cn.db")
    try:
        new, report = ai_rewrite.rewrite_draft(store, "run1", draft, profile, "Backend")
    finally:
        store.close()

    assert route.call_count == 1
    body = sent[0]
    assert body["model"] == "openai/gpt-oss-20b"
    assert body["response_format"] == {"type": "json_object"}
    assert "alex@example.com" not in json.dumps(body)
    assert route.calls[0].request.headers["authorization"].startswith("Bearer gsk_test")

    assert report["status"] == "applied" and report["accepted"] == 1
    assert "- Coached 3 junior engineers" in new["content"]
    assert validate_resume(new["content"], new["claims"], profile, JD)["valid"]
    cin, cout = litellm.cost_per_token(
        model="groq/openai/gpt-oss-20b", prompt_tokens=700, completion_tokens=300
    )
    assert report["prompt_tokens"] == 700 and report["completion_tokens"] == 300
    assert report["cost_usd"] == pytest.approx(cin + cout) and report["cost_usd"] > 0
