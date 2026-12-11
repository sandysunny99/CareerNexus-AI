"""Profile context memory (SkillBridge ATS).

Idea re-implemented from volcengine/OpenViking (AGPL-3.0; no code copied):
context is a browsable file tree with URIs, every entry and folder has a
generated L0 abstract (one line) and L1 overview (key points), and the full
content (L2) is read only when needed. Search is scoped to a subtree.

Layout under ``<custom data dir>/memory`` (one JSON file per entry):

    sb://profile/basics/...        name line, headline, summary, contact
    sb://profile/experience/...    one entry per role (from resumes or by hand)
    sb://profile/projects/...
    sb://profile/education/...
    sb://profile/skills/...
    sb://profile/certifications/...
    sb://profile/languages/...
    sb://preferences/main          target roles, locations, languages, work
                                   authorisation, deal-breakers (structured)
    sb://memories/outcomes/...     what happened with each application
    sb://memories/insights/...     lessons distilled from outcomes

Everything is local files: export, import and delete work on the whole tree.
"""

import json
import math
import re
import shutil
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from app.skillbridge.datasets import custom_dir
from app.skillbridge.resume_profile import split_sections
from app.skillbridge.taxonomy import find_skill_terms

SCHEME = "sb://"
NAMESPACES = ("profile", "preferences", "memories")
PROFILE_SECTIONS = (
    "basics",
    "experience",
    "projects",
    "education",
    "skills",
    "certifications",
    "languages",
)
_SEGMENT_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,63}$")
MAX_CONTENT = 20_000
MAX_ENTRIES = 2_000

DEFAULT_PREFERENCES: dict[str, Any] = {
    "target_roles": [],
    "locations": [],
    "open_to_remote": True,
    "open_to_relocation": False,
    "languages": [],  # [{"name": "English", "level": "C1"}]
    "work_authorization": [],  # e.g. ["India", "EU"]
    "deal_breakers": [],  # phrases that rule a job out, e.g. "night shifts"
    "work_style": [],  # e.g. ["mentoring", "remote-first", "startup"]
    "salary_min": None,
    "hours_per_week": 8,
}


def memory_root() -> Path:
    return custom_dir() / "memory"


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def slugify(text: str, fallback: str = "item") -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:60].strip("-")
    return slug or fallback


def parse_uri(uri: str) -> list[str]:
    """Validate an sb:// URI and return its path segments."""
    if not uri.startswith(SCHEME):
        raise ValueError("URIs start with sb://")
    parts = [p for p in uri[len(SCHEME) :].strip("/").split("/") if p]
    if parts and parts[0] not in NAMESPACES:
        raise ValueError(f"Unknown namespace; use one of {', '.join(NAMESPACES)}.")
    if any(not _SEGMENT_RE.match(p) for p in parts):
        raise ValueError("URI segments use lowercase letters, digits, '-' or '_'.")
    if len(parts) > 6:
        raise ValueError("URIs are at most 6 levels deep.")
    return parts


def _entry_path(parts: list[str]) -> Path:
    return memory_root().joinpath(*parts[:-1], f"{parts[-1]}.json")


def _dir_path(parts: list[str]) -> Path:
    return memory_root().joinpath(*parts)


# ---------------------------------------------------------------- layers


def abstract(text: str, limit: int = 140) -> str:
    """L0: the first meaningful line, trimmed to one short sentence."""
    for line in text.splitlines():
        line = line.strip(" -*•\t#")
        if line:
            first = re.split(r"(?<=[.!?])\s", line)[0]
            return first if len(first) <= limit else first[: limit - 1] + "…"
    return ""


def overview(text: str, max_points: int = 5) -> dict[str, Any]:
    """L1: key lines plus the skills they mention."""
    lines = [ln.strip(" -*•\t") for ln in text.splitlines() if ln.strip(" -*•\t")]
    return {
        "points": lines[:max_points],
        "skills": sorted(find_skill_terms(text)),
        "lines": len(lines),
    }


# ---------------------------------------------------------------- CRUD


def write_entry(
    uri: str,
    content: str,
    *,
    title: str = "",
    tags: list[str] | None = None,
    source: str = "manual",
    data: dict[str, Any] | None = None,
) -> dict[str, Any]:
    parts = parse_uri(uri)
    if len(parts) < 2:
        raise ValueError(
            "Write to an entry inside a namespace, e.g. sb://profile/skills/main."
        )
    if len(content) > MAX_CONTENT:
        raise ValueError(f"Content is limited to {MAX_CONTENT} characters.")
    path = _entry_path(parts)
    if not path.exists() and count_entries() >= MAX_ENTRIES:
        raise ValueError(f"The memory holds at most {MAX_ENTRIES} entries.")
    existing = read_raw(uri) if path.exists() else None
    entry = {
        "uri": SCHEME + "/".join(parts),
        "title": title
        or (existing or {}).get("title")
        or abstract(content)
        or parts[-1],
        "content": content,
        "tags": tags if tags is not None else (existing or {}).get("tags", []),
        "source": source,
        "data": data if data is not None else (existing or {}).get("data"),
        "created": (existing or {}).get("created", _now()),
        "updated": _now(),
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(entry, indent=2), encoding="utf-8")
    return entry


def read_raw(uri: str) -> dict[str, Any] | None:
    path = _entry_path(parse_uri(uri))
    if not path.is_file():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


def read_entry(uri: str, level: int = 2) -> dict[str, Any] | None:
    """Read an entry at L0 (abstract), L1 (overview) or L2 (full content)."""
    raw = read_raw(uri)
    if raw is None:
        return None
    out = {k: raw[k] for k in ("uri", "title", "tags", "source", "updated")}
    out["abstract"] = abstract(raw["content"])
    if level >= 1:
        out["overview"] = overview(raw["content"])
    if level >= 2:
        out["content"] = raw["content"]
        out["data"] = raw.get("data")
    return out


def delete_uri(uri: str) -> int:
    """Delete an entry or a whole folder; returns how many entries went."""
    parts = parse_uri(uri)
    if not parts:
        raise ValueError("Use delete_all() to clear the whole memory.")
    path = _entry_path(parts)
    if path.is_file():
        path.unlink()
        return 1
    folder = _dir_path(parts)
    if folder.is_dir():
        n = sum(1 for _ in folder.rglob("*.json"))
        shutil.rmtree(folder)
        return n
    return 0


def _iter_entries(parts: list[str]) -> list[dict[str, Any]]:
    folder = _dir_path(parts)
    if not folder.is_dir():
        single = _entry_path(parts) if parts else None
        return (
            [json.loads(single.read_text(encoding="utf-8"))]
            if single and single.is_file()
            else []
        )
    out = []
    for path in sorted(folder.rglob("*.json")):
        try:
            out.append(json.loads(path.read_text(encoding="utf-8")))
        except (OSError, ValueError):
            continue
    return out


def count_entries() -> int:
    root = memory_root()
    return sum(1 for _ in root.rglob("*.json")) if root.is_dir() else 0


def list_dir(uri: str = SCHEME) -> dict[str, Any]:
    """`ls`: child folders (with L0 summaries) and entries (with L0 abstracts)."""
    parts = parse_uri(uri)
    folder = _dir_path(parts)
    folders, entries = [], []
    if folder.is_dir():
        for child in sorted(folder.iterdir()):
            if child.is_dir():
                child_uri = SCHEME + "/".join([*parts, child.name])
                folders.append(
                    {"uri": child_uri, "name": child.name, **folder_summary(child_uri)}
                )
            elif child.suffix == ".json":
                raw = json.loads(child.read_text(encoding="utf-8"))
                entries.append(
                    {
                        "uri": raw["uri"],
                        "title": raw["title"],
                        "abstract": abstract(raw["content"]),
                        "updated": raw["updated"],
                    }
                )
    elif not parts:
        folders = [
            {"uri": SCHEME + ns, "name": ns, **folder_summary(SCHEME + ns)}
            for ns in NAMESPACES
        ]
    return {"uri": uri, "folders": folders, "entries": entries}


def folder_summary(uri: str) -> dict[str, Any]:
    """Generated L0/L1 for a folder: entry count, top skills, latest titles."""
    entries = _iter_entries(parse_uri(uri))
    skills = Counter(s for e in entries for s in find_skill_terms(e["content"]))
    titles = [
        e["title"] for e in sorted(entries, key=lambda e: e["updated"], reverse=True)
    ]
    if not entries:
        l0 = "Empty."
    else:
        l0 = f"{len(entries)} entr{'y' if len(entries) == 1 else 'ies'}"
        if skills:
            l0 += " · " + ", ".join(s for s, _ in skills.most_common(3))
    return {
        "abstract": l0,
        "overview": {
            "count": len(entries),
            "top_skills": [s for s, _ in skills.most_common(10)],
            "latest": titles[:5],
        },
    }


def tree(uri: str = SCHEME, depth: int = 3) -> dict[str, Any]:
    node = list_dir(uri)
    if depth > 1:
        node["folders"] = [
            tree(f["uri"], depth - 1) | {"abstract": f["abstract"]}
            for f in node["folders"]
        ]
    return node


# ---------------------------------------------------------------- search


def _tokens(text: str) -> list[str]:
    return re.findall(r"[a-z0-9+#.]+", text.lower())


def find(query: str, scope: str = SCHEME, limit: int = 10) -> list[dict[str, Any]]:
    """BM25 search over entries under ``scope`` (title weighted ×2)."""
    entries = _iter_entries(parse_uri(scope))
    q = [t for t in _tokens(query) if len(t) > 1]
    if not entries or not q:
        return []
    docs = [_tokens(e["title"]) * 2 + _tokens(e["content"]) for e in entries]
    n = len(docs)
    avgdl = sum(len(d) for d in docs) / n or 1
    df = Counter(t for d in docs for t in set(d))
    k1, b = 1.5, 0.75
    results = []
    for e, d in zip(entries, docs):
        tf = Counter(d)
        score = 0.0
        for t in q:
            if t not in tf:
                continue
            idf = math.log(1 + (n - df[t] + 0.5) / (df[t] + 0.5))
            score += (
                idf * tf[t] * (k1 + 1) / (tf[t] + k1 * (1 - b + b * len(d) / avgdl))
            )
        if score > 0:
            snippet = next(
                (
                    ln.strip()
                    for ln in e["content"].splitlines()
                    if any(t in ln.lower() for t in q)
                ),
                abstract(e["content"]),
            )
            results.append(
                {
                    "uri": e["uri"],
                    "title": e["title"],
                    "score": round(score, 3),
                    "snippet": snippet[:200],
                }
            )
    return sorted(results, key=lambda r: -r["score"])[:limit]


# ---------------------------------------------------------------- profile


def import_resume(text: str, source: str = "resume") -> list[str]:
    """Split a resume into profile entries (one per role / project); returns URIs."""
    from app.skillbridge.resume_profile import DATE_RANGE_RE

    sections = split_sections(text)
    written: list[str] = []
    header = [
        ln.strip() for ln in sections.get("header", "").splitlines() if ln.strip()
    ]
    basics = "\n".join(header[:4])
    if sections.get("summary"):
        basics += "\n\nSummary\n" + sections["summary"]
    if basics.strip():
        written.append(
            write_entry(
                "sb://profile/basics/main", basics, title="Basics", source=source
            )["uri"]
        )

    for section in ("experience", "projects"):
        body = sections.get(section, "")
        block: list[str] = []
        blocks: list[list[str]] = []
        for line in body.splitlines():
            if DATE_RANGE_RE.search(line) and block:
                blocks.append(block)
                block = []
            if line.strip():
                block.append(line)
        if block:
            blocks.append(block)
        for blk in blocks:
            title = blk[0].strip()
            slug = slugify(DATE_RANGE_RE.sub("", title), section)
            uri = f"sb://profile/{section}/{slug}"
            written.append(
                write_entry(uri, "\n".join(blk), title=title, source=source)["uri"]
            )

    for section in ("education", "skills", "certifications"):
        if sections.get(section):
            uri = f"sb://profile/{section}/main"
            written.append(
                write_entry(
                    uri, sections[section], title=section.capitalize(), source=source
                )["uri"]
            )
    return written


def get_preferences() -> dict[str, Any]:
    raw = read_raw("sb://preferences/main")
    prefs = dict(DEFAULT_PREFERENCES)
    if raw and isinstance(raw.get("data"), dict):
        prefs.update(raw["data"])
    return prefs


def _render_preferences(p: dict[str, Any]) -> str:
    langs = (
        ", ".join(f"{x.get('name')} ({x.get('level', '?')})" for x in p["languages"])
        or "not set"
    )
    return "\n".join(
        [
            f"Target roles: {', '.join(p['target_roles']) or 'not set'}",
            f"Locations: {', '.join(p['locations']) or 'not set'}"
            f" · remote {'ok' if p['open_to_remote'] else 'no'}"
            f" · relocation {'ok' if p['open_to_relocation'] else 'no'}",
            f"Languages: {langs}",
            f"Work authorisation: {', '.join(p['work_authorization']) or 'not set'}",
            f"Deal-breakers: {', '.join(p['deal_breakers']) or 'none'}",
            f"Work style: {', '.join(p['work_style']) or 'not set'}",
            f"Minimum salary: {p['salary_min'] or 'not set'}",
        ]
    )


def set_preferences(update: dict[str, Any]) -> dict[str, Any]:
    prefs = get_preferences()
    for key, value in update.items():
        if key not in DEFAULT_PREFERENCES:
            raise ValueError(f"Unknown preference '{key}'.")
        default = DEFAULT_PREFERENCES[key]
        if isinstance(default, list):
            if not isinstance(value, list):
                raise ValueError(f"'{key}' must be a list.")
            if key == "languages":
                if not all(
                    isinstance(v, dict) and isinstance(v.get("name"), str)
                    for v in value
                ):
                    raise ValueError(
                        "languages items look like {'name': 'English', 'level': 'C1'}."
                    )
            elif not all(isinstance(v, str) and len(v) <= 80 for v in value):
                raise ValueError(f"'{key}' must be a list of short strings.")
        elif isinstance(default, bool) and not isinstance(value, bool):
            raise ValueError(f"'{key}' must be true or false.")
        prefs[key] = value
    write_entry(
        "sb://preferences/main",
        _render_preferences(prefs),
        title="Job preferences",
        source="manual",
        data=prefs,
    )
    return prefs


def profile_text() -> str:
    """The profile as one resume-like text, so the ATS engine can score it."""
    order = (
        "basics",
        "experience",
        "projects",
        "education",
        "skills",
        "certifications",
        "languages",
    )
    headings = {
        "experience": "Experience",
        "projects": "Projects",
        "education": "Education",
        "skills": "Skills",
        "certifications": "Certifications",
        "languages": "Languages",
    }
    chunks: list[str] = []
    for section in order:
        entries = _iter_entries(["profile", section])
        if not entries:
            continue
        if section in headings:
            chunks.append(headings[section])
        chunks.extend(e["content"].strip() for e in entries)
        chunks.append("")
    prefs = get_preferences()
    if prefs["languages"] and not _iter_entries(["profile", "languages"]):
        chunks += [
            "Languages",
            ", ".join(
                f"{x['name']} ({x.get('level', '')})" for x in prefs["languages"]
            ),
        ]
    return "\n".join(chunks).strip()


def profile_strength() -> dict[str, Any]:
    """Share of the things a strong profile has, with what's missing."""
    prefs = get_preferences()
    text = profile_text()
    checks = [
        ("Basics or summary", bool(_iter_entries(["profile", "basics"]))),
        (
            "At least one role in experience",
            bool(_iter_entries(["profile", "experience"])),
        ),
        ("At least one project", bool(_iter_entries(["profile", "projects"]))),
        ("Education", bool(_iter_entries(["profile", "education"]))),
        ("Five or more recognised skills", len(find_skill_terms(text)) >= 5),
        (
            "Numbers in your bullet points",
            bool(
                re.search(r"\d+%|\d+[kKmM]?\s+(users|requests|services|clients)", text)
            ),
        ),
        ("Languages", bool(prefs["languages"])),
        ("Target roles", bool(prefs["target_roles"])),
        (
            "Locations or remote preference",
            bool(prefs["locations"]) or prefs["open_to_remote"],
        ),
        ("Work authorisation", bool(prefs["work_authorization"])),
    ]
    done = sum(1 for _, ok in checks if ok)
    return {
        "percent": round(100 * done / len(checks)),
        "checks": [{"item": name, "done": ok} for name, ok in checks],
        "missing": [name for name, ok in checks if not ok],
    }


def remember_outcome(key: str, text: str, data: dict[str, Any]) -> str:
    """Store what happened with an application as an experience memory."""
    uri = f"sb://memories/outcomes/{slugify(key, 'application')}"
    return write_entry(
        uri, text, title=abstract(text), source="application", data=data
    )["uri"]


def export_all() -> dict[str, Any]:
    return {
        "format": "skillbridge-memory/1",
        "exported": _now(),
        "entries": _iter_entries([]),
    }


def import_all(payload: dict[str, Any], replace: bool = False) -> int:
    if payload.get("format") != "skillbridge-memory/1":
        raise ValueError("Not a SkillBridge memory export.")
    entries = payload.get("entries")
    if not isinstance(entries, list):
        raise ValueError("The export has no entries list.")
    for e in entries:
        parse_uri(str(e.get("uri", "")))  # validate everything before writing anything
    if replace:
        delete_all()
    for e in entries:
        write_entry(
            e["uri"],
            str(e.get("content", "")),
            title=str(e.get("title", "")),
            tags=list(e.get("tags") or []),
            source=str(e.get("source", "import")),
            data=e.get("data"),
        )
    return len(entries)


def delete_all() -> None:
    shutil.rmtree(memory_root(), ignore_errors=True)
