"""Load the candidate profile the user approved, as versioned evidence.

The profile is the SkillBridge context memory (``sb://profile/...``), which
only the user writes (by hand or by importing their own resume). A run
records the profile and preference versions it used, and every line becomes
an evidence item that resume claims must point to.
"""

import hashlib
import json
from dataclasses import dataclass
from typing import Any

from app.skillbridge import profile_memory


@dataclass(frozen=True)
class Evidence:
    evidence_id: str
    uri: str
    section: str
    text: str


@dataclass
class CandidateProfile:
    profile_id: str
    version: str
    preferences_version: str
    text: str
    preferences: dict[str, Any]
    entries: list[dict[str, Any]]
    evidence: list[Evidence]


def _sha(data: str) -> str:
    return hashlib.sha256(data.encode("utf-8")).hexdigest()


def evidence_id(uri: str, line: str) -> str:
    return _sha(f"{uri}\n{line}")[:16]


def load_profile(profile_id: str = "default") -> CandidateProfile | None:
    """The current profile, or None when the user has not added one yet."""
    entries = sorted(
        profile_memory._iter_entries(["profile"]), key=lambda e: e.get("uri", "")
    )
    entries = [e for e in entries if (e.get("content") or "").strip()]
    if not entries:
        return None
    prefs = profile_memory.get_preferences()
    version = _sha(json.dumps([[e["uri"], e["content"]] for e in entries]))[:20]
    prefs_version = _sha(json.dumps(prefs, sort_keys=True, default=str))[:20]
    evidence: list[Evidence] = []
    seen: set[str] = set()
    for entry in entries:
        section = entry["uri"].removeprefix(profile_memory.SCHEME).split("/")[1]
        for raw in entry["content"].splitlines():
            line = raw.strip()
            if not line:
                continue
            eid = evidence_id(entry["uri"], line)
            if eid in seen:
                continue
            seen.add(eid)
            evidence.append(Evidence(eid, entry["uri"], section, line))
    return CandidateProfile(
        profile_id=profile_id,
        version=version,
        preferences_version=prefs_version,
        text=profile_memory.profile_text(),
        preferences=prefs,
        entries=entries,
        evidence=evidence,
    )
