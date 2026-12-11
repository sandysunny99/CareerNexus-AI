"""Deterministic job-description analyser (SkillBridge ATS, spec §5.3).

Required vs preferred skills via cue rules and section headers, hard
constraints with severity, importance weights, seniority and a JD quality
check. Results are cached by the SHA-256 of the normalised JD text.
"""

import hashlib
import re
from dataclasses import dataclass, field
from functools import lru_cache

from app.skillbridge.resume_profile import detect_degree_level
from app.skillbridge.taxonomy import find_skill_terms

_PREFERRED_CUES = re.compile(
    r"\b(nice to have|nice-to-have|preferred|bonus|a plus|is a plus|plus|desirable|good to have|optional|familiarity with)\b",
    re.IGNORECASE,
)
_REQUIRED_CUES = re.compile(
    r"\b(must|required|requirements?|minimum|mandatory|essential|need to have|proficien\w*|strong)\b",
    re.IGNORECASE,
)
_PREFERRED_HEADERS = re.compile(
    r"^(nice to have|preferred|bonus|good to have|desirable)", re.IGNORECASE
)
_REQUIRED_HEADERS = re.compile(
    r"^(requirements|required|must have|must-have|qualifications|what you('| wi)ll need|who you are|skills)",
    re.IGNORECASE,
)
_RESP_HEADERS = re.compile(
    r"^(responsibilities|what you('| wi)ll do|the role|duties)", re.IGNORECASE
)
_YEARS_RE = re.compile(
    r"(\d{1,2})\s*\+?\s*(?:-\s*\d{1,2}\s*)?(?:years?|yrs?)(?:\s+of)?(?:\s+\w+){0,4}?\s+(?:experience|exp)",
    re.IGNORECASE,
)
_SENIOR_RE = re.compile(
    r"\b(senior|sr\.?|lead|principal|staff|architect|head of)\b", re.IGNORECASE
)
_JUNIOR_RE = re.compile(
    r"\b(junior|jr\.?|entry[- ]level|graduate|fresher|intern(ship)?|trainee|associate)\b",
    re.IGNORECASE,
)
_GENDER_CODED = (
    "rockstar",
    "ninja",
    "dominant",
    "aggressive",
    "guru",
    "manpower",
    "he will",
    "salesman",
)
_SALARY_RE = re.compile(
    r"(salary|compensation|ctc|lpa|\$\s?\d|₹|€|£|per annum)", re.IGNORECASE
)
_LOCATION_RE = re.compile(r"(remote|hybrid|on-?site|location|based in)", re.IGNORECASE)

TARGET_LEVEL = {"entry": 2, "mid": 3, "senior": 4}


@dataclass
class Constraint:
    kind: str  # min_years | degree
    value: float
    severity: str  # blocking | review | info
    source: str


@dataclass
class JDAnalysis:
    jd_hash: str
    title: str
    required: dict[str, float]  # canonical skill -> normalised weight
    preferred: dict[str, float]
    surface_terms: dict[str, str]  # canonical skill -> term as written in the JD
    min_years: float | None
    degree_level: int
    seniority: str
    constraints: list[Constraint] = field(default_factory=list)
    responsibilities: list[str] = field(default_factory=list)
    quality_issues: list[str] = field(default_factory=list)

    @property
    def target_level(self) -> int:
        return TARGET_LEVEL[self.seniority]


def normalise_jd(text: str) -> str:
    return re.sub(r"[ \t]+", " ", text.replace("\r\n", "\n")).strip()


def _title(lines: list[str]) -> str:
    for line in lines[:5]:
        cleaned = re.sub(
            r"^(job title|title|role|position)\s*:\s*", "", line, flags=re.IGNORECASE
        )
        cleaned = cleaned.strip("#*- ").strip()
        if cleaned and len(cleaned) <= 80:
            return cleaned
    return ""


def _seniority(title: str, text: str, min_years: float | None) -> str:
    if _SENIOR_RE.search(title):
        return "senior"
    if _JUNIOR_RE.search(title):
        return "entry"
    if min_years is not None:
        if min_years >= 5:
            return "senior"
        if min_years <= 1:
            return "entry"
        return "mid"
    if _JUNIOR_RE.search(text):
        return "entry"
    return "mid"


def _quality_issues(text: str, min_years: float | None) -> list[str]:
    issues: list[str] = []
    lowered = text.lower()
    coded = [w for w in _GENDER_CODED if w in lowered]
    if coded:
        issues.append(
            f"Coded or exclusionary wording: {', '.join(coded)}. Consider neutral terms."
        )
    if not _SALARY_RE.search(text):
        issues.append("No salary or compensation range stated.")
    if not _LOCATION_RE.search(text):
        issues.append("No location or remote/on-site policy stated.")
    if min_years is not None and min_years > 15:
        issues.append(f"{min_years:g}+ years is an unusually high requirement.")
    return issues


@lru_cache(maxsize=256)
def _analyse_cached(jd_hash: str, text: str) -> JDAnalysis:
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    title = _title(lines)
    raw_required: dict[str, float] = {}
    raw_preferred: dict[str, float] = {}
    surface: dict[str, str] = {}
    responsibilities: list[str] = []
    mode = "neutral"  # neutral | required | preferred | resp
    total = max(len(lines), 1)

    for idx, line in enumerate(lines):
        header = line.strip("#*:- ").strip()
        found = find_skill_terms(line)
        # A line that names skills is content, never a section header
        # ("- Must have Apex" is a requirement, not a "Must have" heading).
        is_header = len(header) <= 40 and not found
        if is_header and _PREFERRED_HEADERS.match(header):
            mode = "preferred"
            continue
        if is_header and _REQUIRED_HEADERS.match(header):
            mode = "required"
            continue
        if is_header and _RESP_HEADERS.match(header):
            mode = "resp"
            continue
        if mode == "resp":
            responsibilities.append(header)

        if not found:
            continue
        if _PREFERRED_CUES.search(line):
            bucket = "preferred"
        elif _REQUIRED_CUES.search(line) or mode == "required":
            bucket = "required"
        elif mode == "preferred":
            bucket = "preferred"
        else:
            bucket = "required"  # skills in responsibilities/body count as expected
        # Importance: earlier lines and repetition weigh more.
        position_bonus = 1.0 + 0.5 * (1 - idx / total)
        target = raw_required if bucket == "required" else raw_preferred
        for skill, term in found.items():
            surface.setdefault(skill, term)
            target[skill] = target.get(skill, 0.0) + position_bonus

    # A skill that is required anywhere is required.
    for skill in list(raw_preferred):
        if skill in raw_required:
            raw_required[skill] += raw_preferred.pop(skill)

    def normalise(d: dict[str, float]) -> dict[str, float]:
        s = sum(d.values())
        return {k: round(v / s, 4) for k, v in d.items()} if s else {}

    years = [float(m.group(1)) for m in _YEARS_RE.finditer(text)]
    min_years = max(years) if years else None
    degree = 0
    constraints: list[Constraint] = []
    if min_years is not None:
        constraints.append(
            Constraint(
                "min_years",
                min_years,
                "blocking",
                f"{min_years:g}+ years of experience",
            )
        )
    for line in lines:
        if re.search(
            r"\b(degree|bachelor|master|phd|b\.tech|m\.tech)\b", line, re.IGNORECASE
        ):
            level = detect_degree_level(line) or (2 if "degree" in line.lower() else 0)
            if level:
                degree = max(degree, level)
                severity = (
                    "info"
                    if _PREFERRED_CUES.search(line) or "equivalent" in line.lower()
                    else "blocking"
                )
                constraints.append(
                    Constraint("degree", level, severity, line.strip("-*•· ")[:160])
                )
                break

    return JDAnalysis(
        jd_hash=jd_hash,
        title=title,
        required=normalise(raw_required),
        preferred=normalise(raw_preferred),
        surface_terms=surface,
        min_years=min_years,
        degree_level=degree,
        seniority=_seniority(title, text, min_years),
        constraints=constraints,
        responsibilities=responsibilities,
        quality_issues=_quality_issues(text, min_years),
    )


def analyse_jd(text: str) -> JDAnalysis:
    """Analyse a JD; identical (normalised) texts hit the cache."""
    norm = normalise_jd(text)
    jd_hash = hashlib.sha256(norm.lower().encode("utf-8")).hexdigest()
    return _analyse_cached(jd_hash, norm)
