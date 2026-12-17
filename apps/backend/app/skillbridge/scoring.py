"""ATS score v2: JD-adaptive, explainable, deterministic (SkillBridge ATS, spec §5.4).

Pipeline: gate → component scores (0–100 or None) → JD-adaptive weights →
weighted sum S_det → explanation. The LLM rubric and the semantic (embedding)
component are optional inputs; when absent, S_final = S_det. The LLM never
produces the score alone.
"""

import copy
import re
from dataclasses import dataclass, field
from typing import Any

from app.services.text_match import keyword_in_text
from app.skillbridge.jd_analyzer import JDAnalysis
from app.skillbridge.resume_profile import DATE_RANGE_RE, ResumeProfile, SkillEvidence
from app.skillbridge.taxonomy import count_skill_mentions, load_taxonomy, related_index

PRIOR_WEIGHTS: dict[str, float] = {
    "req": 0.30,
    "kw": 0.15,
    "sem": 0.15,
    "exp": 0.12,
    "pref": 0.08,
    "title": 0.06,
    "edu": 0.05,
    "struct": 0.05,
    "impact": 0.04,
}
COMPONENT_LABELS = {
    "req": "Required skills",
    "pref": "Preferred skills",
    "kw": "Exact keyword match",
    "sem": "Semantic fit",
    "exp": "Experience",
    "title": "Job title",
    "edu": "Education",
    "struct": "Structure",
    "impact": "Impact bullets",
}
MATCH_EXACT = 1.0
MATCH_RELATED = 0.4
EVIDENCE_PRACTICE = 1.0
EVIDENCE_LIST_ONLY = 0.6
LLM_FUSION_LAMBDA = 0.25

_ACTION_VERBS = frozenset(
    "built led designed developed implemented created launched improved reduced increased automated "
    "optimized optimised migrated delivered architected managed owned scaled deployed shipped mentored "
    "analyzed analysed engineered refactored integrated wrote trained established streamlined".split()
)
INJECTION_PATTERNS = re.compile(
    r"(ignore (all |any )?(previous|prior|above) (instructions|prompts)|disregard .{0,30}instructions|"
    r"(rate|score|rank) (this|me|the) (candidate|resume)?\s*(as |at )?(100|10/10|highest|top)|"
    r"you are (now )?(a|an) |system prompt|as an ai language model)",
    re.IGNORECASE,
)


@dataclass
class GateResult:
    constraint: str
    status: str  # pass | fail | unknown
    severity: str
    detail: str


@dataclass
class ScoreResult:
    final_score: float
    deterministic_score: float
    components: dict[str, float | None]
    weights: dict[str, float]
    contributions: dict[str, float]
    gate: list[GateResult]
    gate_status: str  # pass | fail | unknown
    matched_skills: list[dict[str, Any]]
    missing_required: list[str]
    missing_preferred: list[str]
    red_flags: list[str]
    llm_rubric_score: float | None = None
    notes: list[str] = field(default_factory=list)


# ---------------------------------------------------------------- weights


def adapt_weights(
    jd: JDAnalysis,
    available: dict[str, float | None],
    overrides: dict[str, float] | None = None,
) -> dict[str, float]:
    """JD-adaptive weights, re-normalised over the evaluable components."""
    w = dict(PRIOR_WEIGHTS)
    if overrides:
        w.update({k: float(v) for k, v in overrides.items() if k in w and v >= 0})
    if jd.seniority == "entry":
        w["exp"] *= 0.5
        w["edu"] *= 1.5
    if len(jd.required) >= 8:
        w["req"] *= 1.2
    usable = {k: v for k, v in w.items() if available.get(k) is not None}
    total = sum(usable.values())
    return {k: v / total for k, v in usable.items()} if total else {}


# ---------------------------------------------------------------- components


def _skill_match(
    skill: str, profile: ResumeProfile
) -> tuple[float, SkillEvidence | None]:
    """Match strength m and the evidence used (exact/alias, else related skill)."""
    ev = profile.skills.get(skill)
    if ev:
        return MATCH_EXACT, ev
    # Resolve equal proficiency by the evidence already used in coverage.
    # The index's stable name order breaks remaining ties across processes.
    candidates = (
        profile.skills[name]
        for name in related_index().get(skill, ())
        if name in profile.skills
    )
    best = max(
        candidates,
        key=lambda item: (
            item.proficiency,
            (EVIDENCE_PRACTICE if item.in_practice else EVIDENCE_LIST_ONLY)
            * item.recency,
        ),
        default=None,
    )
    return (MATCH_RELATED, best) if best else (0.0, None)


def coverage_score(weights: dict[str, float], profile: ResumeProfile) -> float | None:
    """S = Σ wᵢ·mᵢ·eᵢ·rᵢ / Σ wᵢ (0–100); None when the JD lists no such skills."""
    if not weights:
        return None
    num = 0.0
    for skill, w in weights.items():
        m, ev = _skill_match(skill, profile)
        if not ev:
            continue
        e = EVIDENCE_PRACTICE if ev.in_practice else EVIDENCE_LIST_ONLY
        num += w * m * e * ev.recency
    return round(100 * num / sum(weights.values()), 1)


def keyword_score(jd: JDAnalysis, profile: ResumeProfile) -> float | None:
    """Literal ATS filter: share of JD skill terms that appear verbatim."""
    terms = list(jd.surface_terms.values())
    if not terms:
        return None
    text = profile.text.lower()
    hits = sum(1 for t in terms if keyword_in_text(t, text))
    return round(100 * hits / len(terms), 1)


def experience_score(jd: JDAnalysis, profile: ResumeProfile) -> float | None:
    """y ≥ y_req → 100, else 100·(y/y_req)^1.5; None when the JD states no years."""
    if not jd.min_years:
        return None
    y = profile.experience_months / 12
    if y >= jd.min_years:
        return 100.0
    return round(100 * (y / jd.min_years) ** 1.5, 1)


def title_score(jd: JDAnalysis, profile: ResumeProfile) -> float | None:
    if not jd.title:
        return None
    headline = "\n".join(profile.lines[:3]).lower()
    if keyword_in_text(jd.title, headline):
        return 100.0
    if keyword_in_text(jd.title, profile.sections.get("summary", "").lower()):
        return 75.0
    stop = {"and", "of", "the", "for", "a", "an", "to", "in", "with", "-", "/"}
    tokens = {t for t in re.findall(r"[a-z+#.]+", jd.title.lower()) if t not in stop}
    if not tokens:
        return 0.0
    head_tokens = set(re.findall(r"[a-z+#.]+", headline))
    return round(50 * len(tokens & head_tokens) / len(tokens), 1)


def education_score(jd: JDAnalysis, profile: ResumeProfile) -> float | None:
    if not jd.degree_level:
        return None
    if profile.degree_level >= jd.degree_level:
        return 100.0
    return round(100 * profile.degree_level / jd.degree_level, 1)


def structure_score(profile: ResumeProfile) -> float:
    """Contact + essential sections present, averaged with date-format consistency."""
    checks = [
        profile.has_email or profile.has_phone,
        bool(profile.sections.get("summary")),
        bool(profile.sections.get("experience")),
        bool(profile.sections.get("education")),
        bool(profile.sections.get("skills")),
    ]
    sections = 100 * sum(checks) / len(checks)
    styles: dict[str, int] = {}
    for m in DATE_RANGE_RE.finditer(profile.text):
        style = (
            "month-name" if m.group("sm") else "numeric" if m.group("sn") else "year"
        )
        styles[style] = styles.get(style, 0) + 1
    if sum(styles.values()) >= 2:
        consistency = 100 * max(styles.values()) / sum(styles.values())
        return round((sections + consistency) / 2, 1)
    return round(sections, 1)


def impact_score(profile: ResumeProfile) -> float | None:
    """Bullets with numbers (0.5), a leading action verb (0.3), sensible length (0.2)."""
    if not profile.bullets:
        return None
    total = 0.0
    for b in profile.bullets:
        words = b.split()
        first = words[0].lower().strip(",.:;") if words else ""
        total += 0.5 * bool(re.search(r"\d", b))
        total += 0.3 * (first in _ACTION_VERBS)
        total += 0.2 * (8 <= len(words) <= 35)
    return round(100 * total / len(profile.bullets), 1)


# ---------------------------------------------------------------- gate & flags


def run_gate(jd: JDAnalysis, profile: ResumeProfile) -> list[GateResult]:
    results: list[GateResult] = []
    for c in jd.constraints:
        if c.kind == "min_years":
            y = profile.experience_months / 12
            if not profile.date_ranges:
                status, detail = "unknown", "No dated experience found in the resume."
            elif y >= c.value:
                status, detail = "pass", f"About {y:.1f} years of dated experience."
            else:
                status, detail = (
                    "fail",
                    f"About {y:.1f} years found; the JD asks for {c.value:g}+.",
                )
            results.append(GateResult(c.source, status, c.severity, detail))
        elif c.kind == "degree":
            if profile.degree_level >= c.value:
                status, detail = "pass", "Degree level meets the requirement."
            elif profile.degree_level == 0:
                status, detail = "unknown", "No degree found in the resume."
            else:
                status, detail = "fail", "Degree level is below the requirement."
            results.append(GateResult(c.source, status, c.severity, detail))
    return results


def gate_status(gate: list[GateResult]) -> str:
    blocking = [g for g in gate if g.severity == "blocking"]
    if any(g.status == "fail" for g in blocking):
        return "fail"
    if any(g.status == "unknown" for g in blocking):
        return "unknown"
    return "pass"


def red_flags(jd: JDAnalysis, profile: ResumeProfile) -> list[str]:
    """Integrity flags. They are reported, never silently penalised."""
    flags: list[str] = []
    if INJECTION_PATTERNS.search(profile.text):
        flags.append(
            "Possible prompt-injection text found in the resume (treated as data, ignored)."
        )
    words = max(len(profile.text.split()), 1)
    stuffed = [s for s in profile.skills if count_skill_mentions(profile.text, s) >= 8]
    mentions = sum(count_skill_mentions(profile.text, s) for s in profile.skills)
    if stuffed or (words > 60 and mentions / words > 0.35):
        detail = f" ({', '.join(stuffed[:5])})" if stuffed else ""
        flags.append(f"Possible keyword stuffing{detail}.")
    uncorroborated = [
        s
        for s in jd.required
        if s in profile.skills and not profile.skills[s].in_practice
    ]
    if uncorroborated:
        flags.append(
            "Required skills listed but not shown in experience or projects: "
            + ", ".join(sorted(uncorroborated))
        )
    ranges = sorted(profile.date_ranges)
    for (s1, e1), (s2, e2) in zip(ranges, ranges[1:]):
        if min(e1, e2) - s2 > 6:
            flags.append(
                "Overlapping roles of more than 6 months (may be fine, worth a check)."
            )
            break
    return flags


# ---------------------------------------------------------------- main entry


def score_resume(
    jd: JDAnalysis,
    profile: ResumeProfile,
    *,
    semantic_score: float | None = None,
    llm_rubric_score: float | None = None,
    weight_overrides: dict[str, float] | None = None,
) -> ScoreResult:
    """Compute the explainable ATS score v2 for one resume against one JD."""
    components: dict[str, float | None] = {
        "req": coverage_score(jd.required, profile),
        "pref": coverage_score(jd.preferred, profile),
        "kw": keyword_score(jd, profile),
        "sem": semantic_score,
        "exp": experience_score(jd, profile),
        "title": title_score(jd, profile),
        "edu": education_score(jd, profile),
        "struct": structure_score(profile),
        "impact": impact_score(profile),
    }
    weights = adapt_weights(jd, components, weight_overrides)
    contributions = {k: round(weights[k] * (components[k] or 0.0), 2) for k in weights}
    s_det = round(sum(contributions.values()), 1)
    s_final = s_det
    notes: list[str] = []
    if llm_rubric_score is not None:
        s_final = round(
            (1 - LLM_FUSION_LAMBDA) * s_det + LLM_FUSION_LAMBDA * llm_rubric_score, 1
        )
    if semantic_score is None:
        notes.append(
            "Semantic (embedding) component is off: set EMBEDDING_* in .env to enable it."
        )

    matched = []
    for skill in [*jd.required, *jd.preferred]:
        m, ev = _skill_match(skill, profile)
        if ev:
            matched.append(
                {
                    "skill": skill,
                    "match": "exact" if m == MATCH_EXACT else f"related ({ev.skill})",
                    "evidence": ev.evidence_line,
                    "contexts": sorted(ev.contexts),
                    "proficiency": ev.proficiency,
                    "required": skill in jd.required,
                }
            )
    gate = run_gate(jd, profile)
    return ScoreResult(
        final_score=s_final,
        deterministic_score=s_det,
        components=components,
        weights={k: round(v, 4) for k, v in weights.items()},
        contributions=contributions,
        gate=gate,
        gate_status=gate_status(gate),
        matched_skills=matched,
        missing_required=[
            s for s in jd.required if _skill_match(s, profile)[1] is None
        ],
        missing_preferred=[
            s for s in jd.preferred if _skill_match(s, profile)[1] is None
        ],
        red_flags=red_flags(jd, profile),
        llm_rubric_score=llm_rubric_score,
        notes=notes,
    )


def with_added_skill(profile: ResumeProfile, skill: str) -> ResumeProfile:
    """A copy of ``profile`` that shows ``skill`` used in recent project work."""
    clone = copy.deepcopy(profile)
    surface = (
        load_taxonomy()[skill].name.lower()
        if skill in load_taxonomy()
        else skill.lower()
    )
    clone.skills[skill] = SkillEvidence(
        skill=skill,
        surface=surface,
        contexts={"projects"},
        months_used=6,
        months_since_last_use=0,
        proficiency=2,
        evidence_line=f"(simulated) project work using {skill}",
        evidence_from_practice=True,
    )
    clone.text = clone.text + f"\n{skill}"
    return clone
