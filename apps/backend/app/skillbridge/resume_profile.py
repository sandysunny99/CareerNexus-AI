"""Deterministic resume profiling from plain text / Markdown (SkillBridge ATS).

Splits the resume into sections with a heading lexicon, reads date ranges,
estimates total experience, and records per-skill evidence: where each skill
appears (skills list / experience / projects), when it was last used, and a
rule-based proficiency level 0–4 (spec §5.1, §5.2). No LLM call.
"""

import re
from dataclasses import dataclass, field
from datetime import date

from app.skillbridge.taxonomy import find_skill_terms

SECTION_HEADINGS: dict[str, tuple[str, ...]] = {
    "summary": ("summary", "profile", "objective", "about me", "professional summary"),
    "experience": (
        "experience",
        "work experience",
        "professional experience",
        "employment",
        "employment history",
        "work history",
        "internships",
        "internship",
    ),
    "projects": ("projects", "personal projects", "academic projects", "key projects"),
    "skills": (
        "skills",
        "technical skills",
        "core skills",
        "technologies",
        "tech stack",
        "core competencies",
    ),
    "education": ("education", "academic background", "qualifications"),
    "certifications": ("certifications", "certificates", "licenses", "awards"),
}

_MONTHS = {
    m: i
    for i, names in enumerate(
        [
            ("jan", "january"),
            ("feb", "february"),
            ("mar", "march"),
            ("apr", "april"),
            ("may",),
            ("jun", "june"),
            ("jul", "july"),
            ("aug", "august"),
            ("sep", "sept", "september"),
            ("oct", "october"),
            ("nov", "november"),
            ("dec", "december"),
        ],
        start=1,
    )
    for m in names
}
_MONTH_RE = r"(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)"


def _point(p: str) -> str:
    return rf"(?:(?P<{p}m>{_MONTH_RE})\.?\s+|(?P<{p}n>\d{{1,2}})/)?(?P<{p}y>(?:19|20)\d{{2}})"


DATE_RANGE_RE = re.compile(
    _point("s")
    + r"\s*(?:-|–|—|to|until)\s*(?:"
    + _point("e")
    + r"|(?P<present>present|current|now|ongoing|today))",
    re.IGNORECASE,
)

_DEGREE_LEVELS: tuple[tuple[int, tuple[str, ...]], ...] = (
    (4, ("phd", "ph.d", "doctorate", "doctor of philosophy")),
    (3, ("master", "m.tech", "mtech", "m.sc", "msc", "mba", "m.s.", "m.e.", "mca")),
    (
        2,
        (
            "bachelor",
            "b.tech",
            "btech",
            "b.e.",
            "b.sc",
            "bsc",
            "b.s.",
            "bca",
            "undergraduate degree",
        ),
    ),
    (1, ("diploma", "associate degree", "associate's")),
)

_EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
_PHONE_CANDIDATE_RE = re.compile(r"\+?\d[\d\s().-]{8,}\d")


def _phone_spans(text: str) -> list[tuple[int, int]]:
    """Spans that look like phone numbers (10–15 digits), not date ranges."""
    spans = []
    for m in _PHONE_CANDIDATE_RE.finditer(text):
        digits = sum(ch.isdigit() for ch in m.group())
        if 10 <= digits <= 15 and not DATE_RANGE_RE.search(m.group()):
            spans.append(m.span())
    return spans


_BULLET_RE = re.compile(r"^\s*(?:[-*•▪◦‣]|\d+[.)])\s+(.*)$")


@dataclass
class SkillEvidence:
    skill: str
    surface: str
    contexts: set[str] = field(default_factory=set)
    months_used: int = 0
    months_since_last_use: int | None = None
    proficiency: int = 0
    evidence_line: str = ""
    evidence_from_practice: bool = False

    @property
    def in_practice(self) -> bool:
        """True when the skill is used in experience or project work."""
        return bool(self.contexts & {"experience", "projects"})

    @property
    def recency(self) -> float:
        """Recency weight r = 0.5^(months_since_last_use / 36); 1.0 if undated."""
        if self.months_since_last_use is None:
            return 1.0
        return 0.5 ** (max(0, self.months_since_last_use) / 36)


@dataclass
class ResumeProfile:
    text: str
    sections: dict[str, str]
    lines: list[str]
    bullets: list[str]
    skills: dict[str, SkillEvidence]
    experience_months: int
    date_ranges: list[tuple[int, int]]
    degree_level: int
    has_email: bool
    has_phone: bool

    @property
    def experience_years(self) -> float:
        return round(self.experience_months / 12, 1)


def _month_index(year: int, month: int) -> int:
    return year * 12 + (month - 1)


def _parse_point(match: re.Match[str], prefix: str) -> int:
    year = int(match.group(f"{prefix}y"))
    month_name = match.group(f"{prefix}m")
    month_num = match.group(f"{prefix}n")
    if month_name:
        month = _MONTHS.get(month_name.lower().rstrip("."), 1)
    elif month_num and 1 <= int(month_num) <= 12:
        month = int(month_num)
    else:
        month = 1
    return _month_index(year, month)


def parse_date_ranges(text: str, today: date) -> list[tuple[int, int]]:
    """Return (start, end) month indexes for every date range in ``text``."""
    now = _month_index(today.year, today.month)
    ranges: list[tuple[int, int]] = []
    for match in DATE_RANGE_RE.finditer(text):
        start = _parse_point(match, "s")
        end = now if match.group("present") else _parse_point(match, "e")
        if end >= start:
            ranges.append((start, min(end, now)))
    return ranges


def merged_months(ranges: list[tuple[int, int]]) -> int:
    """Total months covered by the union of ranges (overlaps counted once)."""
    total = 0
    current: tuple[int, int] | None = None
    for start, end in sorted(ranges):
        if current is None or start > current[1]:
            if current:
                total += current[1] - current[0]
            current = (start, end)
        else:
            current = (current[0], max(current[1], end))
    if current:
        total += current[1] - current[0]
    return total


def _heading_key(line: str) -> str | None:
    cleaned = re.sub(r"[#*_:|]", "", line).strip().lower()
    if not cleaned or len(cleaned) > 40:
        return None
    for key, names in SECTION_HEADINGS.items():
        if cleaned in names:
            return key
    return None


def split_sections(text: str) -> dict[str, str]:
    """Split resume text into sections using a heading lexicon."""
    sections: dict[str, list[str]] = {"header": []}
    current = "header"
    for line in text.splitlines():
        key = _heading_key(line)
        if key:
            current = key
            sections.setdefault(current, [])
            continue
        sections.setdefault(current, []).append(line)
    return {k: "\n".join(v).strip() for k, v in sections.items()}


def detect_degree_level(text: str) -> int:
    lowered = text.lower()
    for level, cues in _DEGREE_LEVELS:
        if any(cue in lowered for cue in cues):
            return level
    return 0


def _experience_blocks(
    section_text: str, today: date
) -> list[tuple[str, tuple[int, int] | None]]:
    """Split an experience/projects section into blocks headed by a date range."""
    blocks: list[tuple[str, tuple[int, int] | None]] = []
    current_lines: list[str] = []
    current_range: tuple[int, int] | None = None
    for line in section_text.splitlines():
        ranges = parse_date_ranges(line, today)
        if ranges:
            if current_lines:
                blocks.append(("\n".join(current_lines), current_range))
            current_lines, current_range = [line], ranges[0]
        else:
            current_lines.append(line)
    if current_lines:
        blocks.append(("\n".join(current_lines), current_range))
    return blocks


def _proficiency(ev: SkillEvidence) -> int:
    """Rule-based proficiency 0–4 from context × years × recency."""
    if not ev.contexts:
        return 0
    if not ev.in_practice:
        return 1
    level = 2
    years = ev.months_used / 12
    if years >= 2:
        level = 3
    if years >= 5:
        level = 4
    if ev.recency < 0.5:
        level -= 1
    return max(1, level)


def build_profile(text: str, today: date | None = None) -> ResumeProfile:
    """Build a :class:`ResumeProfile` from resume text."""
    today = today or date.today()
    now = _month_index(today.year, today.month)
    sections = split_sections(text)
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    bullets = [
        m.group(1).strip() for ln in text.splitlines() if (m := _BULLET_RE.match(ln))
    ]

    skills: dict[str, SkillEvidence] = {}

    def note(section: str, block_text: str, rng: tuple[int, int] | None) -> None:
        for name, surface in find_skill_terms(block_text).items():
            ev = skills.setdefault(name, SkillEvidence(skill=name, surface=surface))
            ev.contexts.add(section)
            if rng and section in ("experience", "projects"):
                ev.months_used += rng[1] - rng[0]
                since = now - rng[1]
                if ev.months_since_last_use is None or since < ev.months_since_last_use:
                    ev.months_since_last_use = since
            practice = section in ("experience", "projects")
            if not ev.evidence_line or (practice and not ev.evidence_from_practice):
                for ln in block_text.splitlines():
                    if surface in ln.lower():
                        ev.evidence_line = ln.strip()[:200]
                        ev.evidence_from_practice = practice
                        break

    for section, body in sections.items():
        if section in ("experience", "projects"):
            for block, rng in _experience_blocks(body, today):
                note(section, block, rng)
        else:
            note(section if section != "header" else "other", body, None)

    for ev in skills.values():
        ev.proficiency = _proficiency(ev)

    exp_ranges = parse_date_ranges(sections.get("experience", ""), today)
    return ResumeProfile(
        text=text,
        sections=sections,
        lines=lines,
        bullets=bullets,
        skills=skills,
        experience_months=merged_months(exp_ranges),
        date_ranges=exp_ranges,
        degree_level=detect_degree_level(sections.get("education", "") or text),
        has_email=bool(_EMAIL_RE.search(text)),
        has_phone=bool(_phone_spans(text)),
    )


_URL_RE = re.compile(r"https?://\S+|(?:linkedin|github)\.com/\S+", re.IGNORECASE)
_PII_WORDS_RE = re.compile(
    r"\b(?:male|female|married|single|divorced|date of birth|dob|age|nationality|religion|gender)\b[:\s]*[^\n,;]*",
    re.IGNORECASE,
)


def redact_pii(text: str) -> str:
    """Blind-mode redaction: name line, emails, phones, URLs, demographic fields."""
    lines = text.splitlines()
    for i, line in enumerate(lines):
        if line.strip():
            lines[i] = "[CANDIDATE]"
            break
    out = "\n".join(lines)
    out = _EMAIL_RE.sub("[EMAIL]", out)
    out = _URL_RE.sub("[URL]", out)
    for start, end in reversed(_phone_spans(out)):
        out = out[:start] + "[PHONE]" + out[end:]
    return _PII_WORDS_RE.sub("[REDACTED]", out)
