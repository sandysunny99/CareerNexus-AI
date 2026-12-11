"""Skill-gap analysis, learning path and score-uplift simulator (spec §5.5).

- gap = max(0, target_level − current_level); target from JD seniority.
- priority = JD_weight × demand × gap × (2 if required else 1).
- learning path = Kahn topological sort over prerequisite edges, then greedy
  packing into weeks under a weekly hour budget.
- uplift Δ = S_final(resume + skill with evidence) − S_final(resume).
"""

from collections import deque
from dataclasses import dataclass
from typing import Any

from app.skillbridge.jd_analyzer import JDAnalysis, analyse_jd
from app.skillbridge.resume_profile import ResumeProfile
from app.skillbridge.scoring import score_resume, with_added_skill
from app.skillbridge.taxonomy import load_taxonomy


@dataclass
class Gap:
    skill: str
    required: bool
    current_level: int
    target_level: int
    gap: int
    jd_weight: float
    demand: float
    priority: float
    cluster: str


def corpus_skill_sets(jd_corpus: list[str]) -> list[set[str]]:
    """Skill set (required + preferred) of each JD in the corpus."""
    return [set(a.required) | set(a.preferred) for a in map(analyse_jd, jd_corpus)]


def skill_demand(skill: str, jd_corpus: list[str] | None) -> float:
    """Market demand in [0.5, 1.0]: 0.5 + 0.5 × share of corpus JDs asking for the skill.

    The corpus is the sample + custom JD datasets, so adding your own JDs
    changes gap priorities. With an empty corpus demand is neutral (1.0).
    """
    if not jd_corpus:
        return 1.0
    sets = corpus_skill_sets(jd_corpus)
    share = sum(1 for s in sets if skill in s) / len(sets)
    return round(0.5 + 0.5 * share, 3)


def adjacent_skills(
    jd: JDAnalysis,
    profile: ResumeProfile,
    jd_corpus: list[str] | None = None,
    *,
    min_count: int = 2,
    min_confidence: float = 0.5,
    min_lift: float = 1.2,
    limit: int = 5,
) -> list[dict[str, Any]]:
    """Pairwise association rules X -> Y over the JD corpus (support, confidence, lift).

    X is a skill this JD asks for; Y is a skill the JD and the resume both lack.
    "JDs asking for X also ask for Y in c% of cases."
    """
    corpus = jd_corpus if jd_corpus is not None else _default_corpus()
    sets = corpus_skill_sets(corpus) if corpus else []
    if not sets:
        return []
    n = len(sets)
    jd_skills = set(jd.required) | set(jd.preferred)
    count: dict[str, int] = {}
    for s in sets:
        for skill in s:
            count[skill] = count.get(skill, 0) + 1
    rules: dict[str, dict[str, Any]] = {}
    for x in jd_skills:
        cx = count.get(x, 0)
        if not cx:
            continue
        for y, cy in count.items():
            if y in jd_skills or y in profile.skills:
                continue
            both = sum(1 for s in sets if x in s and y in s)
            if both < min_count:
                continue
            confidence = both / cx
            lift = confidence / (cy / n)
            if confidence >= min_confidence and lift >= min_lift:
                best = rules.get(y)
                if best is None or confidence > best["confidence"]:
                    rules[y] = {
                        "skill": y,
                        "because_of": x,
                        "support": round(both / n, 3),
                        "confidence": round(confidence, 3),
                        "lift": round(lift, 2),
                    }
    return sorted(rules.values(), key=lambda r: (-r["confidence"], -r["lift"]))[:limit]


def _default_corpus() -> list[str]:
    from app.skillbridge.datasets import jd_corpus

    return jd_corpus()


def find_gaps(
    jd: JDAnalysis, profile: ResumeProfile, jd_corpus: list[str] | None = None
) -> list[Gap]:
    """Gaps sorted by priority. ``jd_corpus=None`` uses the dataset JD corpus."""
    if jd_corpus is None:
        jd_corpus = _default_corpus()
    taxonomy = load_taxonomy()
    gaps: list[Gap] = []
    for bucket, required in ((jd.required, True), (jd.preferred, False)):
        for skill, weight in bucket.items():
            current = (
                profile.skills[skill].proficiency if skill in profile.skills else 0
            )
            target = jd.target_level if required else max(2, jd.target_level - 1)
            g = max(0, target - current)
            if g == 0:
                continue
            demand = skill_demand(skill, jd_corpus)
            # Bucket weights each sum to 1; rescale so 1.0 = an average required
            # skill and preferred skills count half, putting both on one scale.
            weight = round(weight * len(bucket) * (1.0 if required else 0.5), 4)
            gaps.append(
                Gap(
                    skill=skill,
                    required=required,
                    current_level=current,
                    target_level=target,
                    gap=g,
                    jd_weight=weight,
                    demand=demand,
                    priority=round(weight * demand * g * (2 if required else 1), 4),
                    cluster=taxonomy[skill].cluster if skill in taxonomy else "Other",
                )
            )
    return sorted(gaps, key=lambda x: x.priority, reverse=True)


def topo_order(skills: list[str], known: set[str]) -> list[str]:
    """Gap skills plus missing prerequisites, ordered prerequisites-first (Kahn)."""
    taxonomy = load_taxonomy()
    needed: set[str] = set()
    stack = list(skills)
    while stack:
        s = stack.pop()
        if s in needed:
            continue
        needed.add(s)
        for p in taxonomy[s].prereqs if s in taxonomy else ():
            if p not in known and p in taxonomy:
                stack.append(p)
    indeg = {s: 0 for s in needed}
    children: dict[str, list[str]] = {s: [] for s in needed}
    for s in needed:
        for p in taxonomy[s].prereqs if s in taxonomy else ():
            if p in needed:
                indeg[s] += 1
                children[p].append(s)
    # Ties broken by original priority order, then name, so output is stable.
    rank = {s: i for i, s in enumerate(skills)}
    queue = deque(
        sorted(
            (s for s, d in indeg.items() if d == 0), key=lambda s: (rank.get(s, 999), s)
        )
    )
    order: list[str] = []
    while queue:
        s = queue.popleft()
        order.append(s)
        for c in sorted(children[s], key=lambda s: (rank.get(s, 999), s)):
            indeg[c] -= 1
            if indeg[c] == 0:
                queue.append(c)
    return order


def learning_path(
    gaps: list[Gap], profile: ResumeProfile, hours_per_week: float = 8.0
) -> dict[str, Any]:
    """Order gap skills and pack them into weeks of ``hours_per_week``."""
    taxonomy = load_taxonomy()
    gap_by_skill = {g.skill: g for g in gaps}
    order = topo_order([g.skill for g in gaps], set(profile.skills))
    hours_per_week = max(1.0, hours_per_week)
    steps: list[dict[str, Any]] = []
    weeks: list[dict[str, Any]] = []
    week_no, week_left = 1, hours_per_week
    week_items: list[dict[str, Any]] = []
    for skill in order:
        info = taxonomy.get(skill)
        base = info.hours if info else 20
        g = gap_by_skill.get(skill)
        hours = round(base * (g.gap / max(g.target_level, 1)) if g else base * 0.5, 1)
        steps.append(
            {
                "skill": skill,
                "hours": hours,
                "reason": "gap in JD" if g else "prerequisite",
                "resource": info.resource if info else "",
                "resource_verified": bool(info and info.resource),
            }
        )
        remaining = hours
        while remaining > 0:
            chunk = round(min(remaining, week_left), 1)
            week_items.append({"skill": skill, "hours": chunk})
            remaining = round(remaining - chunk, 1)
            week_left = round(week_left - chunk, 1)
            if week_left <= 0:
                weeks.append({"week": week_no, "items": week_items})
                week_no, week_left, week_items = week_no + 1, hours_per_week, []
    if week_items:
        weeks.append({"week": week_no, "items": week_items})
    return {
        "hours_per_week": hours_per_week,
        "total_hours": round(sum(s["hours"] for s in steps), 1),
        "steps": steps,
        "weeks": weeks,
    }


def uplift_simulator(
    jd: JDAnalysis, profile: ResumeProfile, gaps: list[Gap]
) -> list[dict[str, Any]]:
    """Score gain per gap skill if it were truly shown in project work."""
    taxonomy = load_taxonomy()
    base = score_resume(jd, profile).final_score
    rows = []
    for g in gaps:
        new = score_resume(jd, with_added_skill(profile, g.skill)).final_score
        delta = round(new - base, 1)
        hours = taxonomy[g.skill].hours if g.skill in taxonomy else 20
        rows.append(
            {
                "skill": g.skill,
                "score_gain": delta,
                "learning_hours": hours,
                "gain_per_hour": round(delta / hours, 3) if hours else 0.0,
            }
        )
    return sorted(rows, key=lambda r: r["gain_per_hour"], reverse=True)


def interview_questions(gaps: list[Gap], profile: ResumeProfile) -> list[str]:
    """Questions aimed at each gap and each weak-evidence (list-only) skill."""
    qs = [
        f"How would you get productive with {g.skill} in your first month? What have you tried so far?"
        for g in gaps[:5]
    ]
    weak = [s for s, ev in profile.skills.items() if not ev.in_practice][:3]
    qs += [
        f"You list {s}. Describe a concrete problem you solved with it (situation, action, result)."
        for s in weak
    ]
    return qs


def radar(jd: JDAnalysis, profile: ResumeProfile) -> list[dict[str, Any]]:
    """Per-cluster JD target vs candidate level (0–4) for a radar chart."""
    taxonomy = load_taxonomy()
    clusters: dict[str, list[tuple[int, int]]] = {}
    for skill in [*jd.required, *jd.preferred]:
        cluster = taxonomy[skill].cluster if skill in taxonomy else "Other"
        have = profile.skills[skill].proficiency if skill in profile.skills else 0
        clusters.setdefault(cluster, []).append((jd.target_level, have))
    return [
        {
            "cluster": c,
            "target": round(sum(t for t, _ in v) / len(v), 2),
            "you": round(sum(h for _, h in v) / len(v), 2),
        }
        for c, v in sorted(clusters.items())
    ]


_ACTION_VERBS = (
    "Built",
    "Led",
    "Designed",
    "Reduced",
    "Increased",
    "Automated",
    "Improved",
    "Launched",
)


def bullet_suggestions(profile: ResumeProfile, limit: int = 5) -> list[dict[str, str]]:
    """XYZ-style rewrites for weak bullets, with [X%] placeholders, never invented numbers."""
    import re

    out: list[dict[str, str]] = []
    for bullet in profile.bullets:
        has_number = bool(re.search(r"\d", bullet))
        first = bullet.split()[0].lower().strip(",.:;") if bullet.split() else ""
        weak_verb = first in {
            "helped",
            "worked",
            "responsible",
            "assisted",
            "did",
            "was",
            "involved",
        }
        if has_number and not weak_verb:
            continue
        core = bullet.rstrip(".")
        if weak_verb:
            core = re.sub(
                r"^(helped|worked|responsible|assisted|did|was|involved)\s+(with|for|on|in|to)?\s*",
                "",
                core,
                flags=re.I,
            )
            core = f"{_ACTION_VERBS[len(out) % len(_ACTION_VERBS)]} {core[:1].lower()}{core[1:]}"
        suggestion = (
            core
            if has_number
            else f"{core}, improving [metric] by [X%] for [N users/teams]"
        )
        out.append(
            {
                "original": bullet,
                "suggestion": suggestion,
                "why": "Lead with a strong verb and add a measurable result. Fill the brackets only with true numbers.",
            }
        )
        if len(out) >= limit:
            break
    return out
