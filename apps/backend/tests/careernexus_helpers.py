"""Shared helpers for the CareerNexus tests (synthetic data only)."""

import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import httpx

FIXTURES = Path(__file__).parent / "fixtures" / "careernexus"


def load_fixture(name: str) -> Any:
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def write_profile() -> None:
    """Write the synthetic profile into the (temp) SkillBridge memory."""
    from app.skillbridge import profile_memory as mem

    data = load_fixture("profile.json")
    mem.write_entry("sb://profile/basics/main", data["basics"], title="Basics")
    for slug, text in data["experience"].items():
        mem.write_entry(f"sb://profile/experience/{slug}", text)
    for slug, text in data["projects"].items():
        mem.write_entry(f"sb://profile/projects/{slug}", text)
    mem.write_entry("sb://profile/education/main", data["education"])
    mem.write_entry("sb://profile/skills/main", data["skills"])
    mem.set_preferences({"work_authorization": ["India"], "open_to_remote": True})


ROUTES = {
    "boards-api.greenhouse.io": "greenhouse_board.json",
    "api.lever.co": "lever_postings.json",
    "api.ashbyhq.com": "ashby_board.json",
}


def board_transport(
    calls: list[str], fail_hosts: set[str] | None = None
) -> httpx.MockTransport:
    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(str(request.url))
        host = request.url.host
        if fail_hosts and host in fail_hosts:
            return httpx.Response(503, json={"error": "unavailable"})
        if host not in ROUTES:
            return httpx.Response(404, json={})
        return httpx.Response(200, json=load_fixture(ROUTES[host]))

    return httpx.MockTransport(handler)


def client_factory(transport: httpx.MockTransport) -> Callable[[], httpx.Client]:
    return lambda: httpx.Client(transport=transport)


ALL_SOURCES = [
    {
        "provider": "greenhouse",
        "board": "examplerobotics",
        "company": "Example Robotics",
    },
    {"provider": "lever", "board": "example-analytics", "company": "Example Analytics"},
    {"provider": "ashby", "board": "example-cloud", "company": "Example Cloud"},
]
