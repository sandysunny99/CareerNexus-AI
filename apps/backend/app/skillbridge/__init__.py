"""SkillBridge ATS: deterministic, explainable ATS score v2 + skill-gap engine.

New module added on top of the Resume-Matcher base (Apache-2.0). Pure Python,
no LLM or embedding calls required; optional semantic / LLM-rubric scores can
be fused in through ``scoring.score_resume``.
"""

from dataclasses import asdict
from typing import Any

from app.skillbridge.gap import (
    adjacent_skills,
    bullet_suggestions,
    find_gaps,
    interview_questions,
    learning_path,
    radar,
    uplift_simulator,
)
from app.skillbridge.jd_analyzer import JDAnalysis, analyse_jd
from app.skillbridge.resume_profile import build_profile
from app.skillbridge.scoring import COMPONENT_LABELS, score_resume


def jd_summary(jd: JDAnalysis) -> dict[str, Any]:
    return {
        "jd_hash": jd.jd_hash,
        "title": jd.title,
        "seniority": jd.seniority,
        "target_level": jd.target_level,
        "required": jd.required,
        "preferred": jd.preferred,
        "min_years": jd.min_years,
        "degree_level": jd.degree_level,
        "constraints": [asdict(c) for c in jd.constraints],
        "responsibilities": jd.responsibilities,
        "quality_issues": jd.quality_issues,
    }


def candidate_report(
    resume_text: str,
    jd_text: str,
    hours_per_week: float = 8.0,
    *,
    semantic: dict[str, Any] | None = None,
    rubric: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Full candidate-mode report: score card, gaps, learning path, uplift.

    ``semantic`` / ``rubric`` are the optional AI results (see ``ai.py``); the
    gaps, uplift and learning path stay deterministic.
    """
    jd = analyse_jd(jd_text)
    profile = build_profile(resume_text)
    result = score_resume(
        jd,
        profile,
        semantic_score=semantic["score"] if semantic else None,
        llm_rubric_score=rubric["score"] if rubric else None,
    )
    gaps = find_gaps(jd, profile)
    return {
        "ai": {"semantic": semantic, "rubric": rubric},
        "jd": jd_summary(jd),
        "score": {
            "final": result.final_score,
            "deterministic": result.deterministic_score,
            "gate_status": result.gate_status,
            "gate": [asdict(g) for g in result.gate],
            "components": [
                {
                    "key": k,
                    "label": COMPONENT_LABELS[k],
                    "score": result.components[k],
                    "weight": result.weights.get(k),
                    "contribution": result.contributions.get(k),
                }
                for k in COMPONENT_LABELS
            ],
            "matched_skills": result.matched_skills,
            "missing_required": result.missing_required,
            "missing_preferred": result.missing_preferred,
            "red_flags": result.red_flags,
            "notes": result.notes,
        },
        "profile": {
            "experience_years": profile.experience_years,
            "degree_level": profile.degree_level,
            "skills": {
                s: {"proficiency": e.proficiency, "contexts": sorted(e.contexts)}
                for s, e in profile.skills.items()
            },
        },
        "gaps": [asdict(g) for g in gaps],
        "radar": radar(jd, profile),
        "learning_path": learning_path(gaps, profile, hours_per_week),
        "uplift": uplift_simulator(jd, profile, gaps),
        "interview_questions": interview_questions(gaps, profile),
        "adjacent_skills": adjacent_skills(jd, profile),
        "bullet_suggestions": bullet_suggestions(profile),
    }


def match_jobs(
    resume_text: str, jd_texts: list[str], ids: list[str] | None = None
) -> list[dict[str, Any]]:
    """One resume vs many JDs, best fit first."""
    profile = build_profile(resume_text)
    rows = []
    for idx, text in enumerate(jd_texts):
        jd = analyse_jd(text)
        r = score_resume(jd, profile)
        rows.append(
            {
                "index": idx,
                "id": ids[idx] if ids else str(idx),
                "title": jd.title or f"Job {idx + 1}",
                "seniority": jd.seniority,
                "score": r.final_score,
                "gate_status": r.gate_status,
                "missing_required": r.missing_required,
            }
        )
    return sorted(rows, key=lambda r: -r["score"])


def job_fit(resume_text: str) -> list[dict[str, Any]]:
    """Match a resume against every JD in the sample + custom datasets."""
    from app.skillbridge.datasets import load_dataset

    ds = load_dataset()
    ids = list(ds.jds)
    rows = match_jobs(resume_text, [ds.jds[i] for i in ids], ids)
    for row in rows:
        row["source"] = ds.sources.get(row["id"], "sample")
    return rows
