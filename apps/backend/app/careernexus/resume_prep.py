"""Evidence-backed resume preparation and its deterministic validator.

Core mode selects and orders lines from the approved profile; it never writes
new sentences. Every output line is a claim that points to the evidence line
it came from, and ``validate_resume`` rejects any output that adds numbers,
dates, employers or skills that are not in the profile, or that still has a
placeholder in it. Optional AI rewording (``ai_rewrite.py``) produces
"rewrite" claims, which must keep every number, name, tool and skill of their
evidence line and add none; the same validator checks them.
"""

import hashlib
import re
from collections import defaultdict
from typing import Any

from app.careernexus.profile import CandidateProfile, Evidence
from app.services.writing_quality import fact_violations
from app.skillbridge.jd_analyzer import analyse_jd
from app.skillbridge.taxonomy import find_skill_terms

MAX_BULLETS_PER_ROLE = 6
MAX_PROJECTS = 3
SECTION_TITLES = {
    "experience": "Experience",
    "projects": "Projects",
    "education": "Education",
    "skills": "Skills",
    "certifications": "Certifications",
    "languages": "Languages",
}
PLACEHOLDER_RE = re.compile(
    r"\[(?:[A-Z][A-Za-z /_-]{1,40}|x+|X+)\]|\{\{?\s*\w+\s*\}?\}|<[A-Z][A-Z_ ]{2,}>|"
    r"\bTODO\b|\bTBD\b|\blorem ipsum\b|\bXX+\b|\bN/A%|\b(?:your|company) name here\b",
    re.IGNORECASE,
)
NUMBER_RE = re.compile(r"\d+(?:[.,]\d+)*")
_BULLET_PREFIX = re.compile(r"^\s*(?:[-*•▪◦‣]|\d+[.)])\s+")


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", _BULLET_PREFIX.sub("", text)).strip().lower()


def _targets(jd_text: str) -> set[str]:
    jd = analyse_jd(jd_text)
    return {*jd.required, *jd.preferred, *find_skill_terms(jd_text)}


def _relevance(line: str, targets: set[str]) -> int:
    hits = len(set(find_skill_terms(line)) & targets)
    return hits * 2 + (1 if NUMBER_RE.search(line) else 0)


def _group(profile: CandidateProfile) -> dict[str, dict[str, list[Evidence]]]:
    """section -> uri -> evidence lines, in profile order."""
    grouped: dict[str, dict[str, list[Evidence]]] = defaultdict(dict)
    for ev in profile.evidence:
        grouped[ev.section].setdefault(ev.uri, []).append(ev)
    return grouped


def prepare_resume(profile: CandidateProfile, jd_text: str) -> dict[str, Any]:
    """Build a tailored resume from profile lines only, with its claim map."""
    targets = _targets(jd_text)
    grouped = _group(profile)
    lines: list[str] = []
    claims: list[dict[str, Any]] = []

    def claim(ev: Evidence, part: str = "line") -> None:
        lines.append(ev.text)
        claims.append(
            {
                "id": f"c{len(claims) + 1}",
                "kind": "line",
                "part": part,
                "section": ev.section,
                "text": ev.text,
                "evidence_ids": [ev.evidence_id],
            }
        )

    for entry in grouped.get("basics", {}).values():
        for ev in entry:
            claim(ev)
    lines.append("")

    for section in ("experience", "projects"):
        entries = list(grouped.get(section, {}).values())
        if not entries:
            continue
        if section == "projects":
            ranked = sorted(
                entries,
                key=lambda e: -sum(_relevance(ev.text, targets) for ev in e[1:]),
            )
            entries = [e for e in entries if e in ranked[:MAX_PROJECTS]]
        lines.append(f"## {SECTION_TITLES[section]}")
        for entry in entries:
            head, bullets = entry[0], entry[1:]
            claim(head)
            order = sorted(
                range(len(bullets)),
                key=lambda i: (-_relevance(bullets[i].text, targets), i),
            )
            for i in order[:MAX_BULLETS_PER_ROLE]:
                claim(bullets[i], part="bullet")
            lines.append("")

    # Skills: every skill the profile shows, JD-relevant ones first.
    skill_evidence: dict[str, list[str]] = defaultdict(list)
    for ev in profile.evidence:
        for skill in find_skill_terms(ev.text):
            skill_evidence[skill].append(ev.evidence_id)
    if skill_evidence:
        ordered = sorted(skill_evidence, key=lambda s: (s not in targets, s.lower()))
        lines.append("## Skills")
        lines.append(", ".join(ordered))
        for skill in ordered:
            claims.append(
                {
                    "id": f"c{len(claims) + 1}",
                    "kind": "skill",
                    "section": "skills",
                    "text": skill,
                    "evidence_ids": skill_evidence[skill][:5],
                }
            )
        lines.append("")

    for section in ("education", "certifications", "languages"):
        entries = list(grouped.get(section, {}).values())
        if not entries:
            continue
        lines.append(f"## {SECTION_TITLES[section]}")
        for entry in entries:
            for ev in entry:
                claim(ev)
        lines.append("")

    content = "\n".join(lines).strip() + "\n"
    matched = sorted(s for s in skill_evidence if s in targets)
    missing = sorted(s for s in _targets(jd_text) if s not in skill_evidence)
    return {
        "content": content,
        "content_hash": hashlib.sha256(content.encode("utf-8")).hexdigest(),
        "claims": claims,
        "matched_skills": matched,
        "unsupported_job_skills": missing,
    }


def _explain(code: str) -> str:
    """Turn a ``fact_violations`` code into words a reader can act on."""
    kind, _, detail = code.partition(":")
    detail = detail.replace(",", ", ")
    return {
        "added_number": "adds a number",
        "dropped_number": "drops a number",
        "added_term": f"adds {detail}",
        "dropped_term": f"drops {detail}",
        "added_skill": f"adds the skill {detail}",
        "dropped_skill": f"drops the skill {detail}",
    }.get(kind, code)


def rewrite_problems(original: str, rewritten: str) -> list[str]:
    """Why ``rewritten`` is not a faithful rewording of ``original`` (empty = fine).

    A rewording keeps every number, name, tool and skill and adds none, stays
    one line, has no placeholder and is not much longer than the original.
    """
    text = rewritten.strip()
    if not text:
        return ["empty"]
    problems = [
        _explain(code)
        for code in fact_violations(
            original, text, known_terms=find_skill_terms(original + "\n" + text)
        )
    ]
    if "\n" in text:
        problems.append("more than one line")
    if PLACEHOLDER_RE.search(text):
        problems.append("placeholder")
    if len(text) > max(int(len(original) * 1.5), len(original) + 60):
        problems.append("too long")
    return problems


def validate_resume(
    content: str, claims: list[dict[str, Any]], profile: CandidateProfile, jd_text: str
) -> dict[str, Any]:
    """Deterministic checks; ``valid`` is False when any error is found."""
    errors: list[str] = []
    warnings: list[str] = []
    by_id = {ev.evidence_id: ev for ev in profile.evidence}
    profile_text = "\n".join(ev.text for ev in profile.evidence)

    claimed_lines: set[str] = set()
    for c in claims:
        evs = [by_id.get(e) for e in c.get("evidence_ids", [])]
        if not evs or any(ev is None for ev in evs):
            errors.append(
                f"Claim {c.get('id')} points to evidence that is not in the profile."
            )
            continue
        if c["kind"] == "line":
            if not any(_norm(c["text"]) in _norm(ev.text) for ev in evs if ev):
                errors.append(
                    f"Claim {c['id']} is not supported by its evidence: “{c['text']}”."
                )
            claimed_lines.add(_norm(c["text"]))
        elif c["kind"] == "rewrite":
            source = " ".join(ev.text for ev in evs if ev)
            problems = rewrite_problems(source, c["text"])
            if problems:
                errors.append(
                    f"Reworded claim {c['id']} changes its evidence "
                    f"({'; '.join(problems)}): “{c['text'][:80]}”."
                )
            claimed_lines.add(_norm(c["text"]))
        elif c["kind"] == "skill":
            if not any(c["text"] in find_skill_terms(ev.text) for ev in evs if ev):
                errors.append(f"Skill “{c['text']}” is not shown by its evidence.")
        else:
            errors.append(f"Claim {c.get('id')} has an unknown kind.")

    skill_claims = {c["text"] for c in claims if c["kind"] == "skill"}
    for raw in content.splitlines():
        line = raw.strip()
        if not line or line.startswith("## "):
            continue
        if _norm(line) in claimed_lines:
            continue
        if {s.strip() for s in line.split(",")} <= skill_claims:
            continue
        errors.append(f"Line has no evidence: “{line[:80]}”.")

    profile_numbers = set(NUMBER_RE.findall(profile_text))
    for number in sorted(set(NUMBER_RE.findall(content)) - profile_numbers):
        errors.append(f"Number or date “{number}” is not in the profile.")

    for match in PLACEHOLDER_RE.finditer(content):
        errors.append(f"Unresolved placeholder “{match.group(0)}”.")

    profile_skills = set(find_skill_terms(profile_text))
    extra = sorted(set(find_skill_terms(content)) - profile_skills)
    for skill in extra:
        errors.append(f"Skill “{skill}” appears in the resume but not in the profile.")

    missing = sorted(s for s in _targets(jd_text) if s not in profile_skills)
    if missing:
        warnings.append(
            "The job asks for skills the profile does not show (not added): "
            + ", ".join(missing[:12])
        )
    return {
        "valid": not errors,
        "errors": errors,
        "warnings": warnings,
        "checks": [
            "every claim cites profile evidence",
            "line claims match their evidence",
            "reworded lines keep the facts of their evidence",
            "no unmapped lines",
            "no new numbers or dates",
            "no placeholders",
            "no skills outside the profile",
        ],
    }
