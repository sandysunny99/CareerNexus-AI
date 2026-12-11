"""SkillBridge matching for a stored posting, with a three-way eligibility."""

from typing import Any

from app.skillbridge.fit import evaluate_fit

ELIGIBLE, INELIGIBLE, UNKNOWN = "eligible", "ineligible", "unknown"


def eligibility(gates: list[dict[str, Any]]) -> tuple[str, list[str]]:
    """eligible: every gate passed; ineligible: any gate failed; else unknown.

    A ``flag`` (for example a work-permit line the profile does not cover
    clearly) or an ``unknown`` gate is never read as a pass.
    """
    reasons = [f"{g['gate']}: {g['detail']}" for g in gates if g["status"] != "pass"]
    if any(g["status"] == "fail" for g in gates):
        return INELIGIBLE, reasons
    if any(g["status"] in ("flag", "unknown") for g in gates):
        return UNKNOWN, reasons
    return ELIGIBLE, reasons


def match_posting(
    title: str,
    company: str,
    location: str,
    description: str,
    profile_text: str,
    prefs: dict[str, Any],
) -> dict[str, Any]:
    """Score one posting against the profile. Deterministic; no LLM call."""
    jd_text = f"{title}\n{company}\nLocation: {location}\n\n{description}"
    fit = evaluate_fit(jd_text, profile_text, prefs)
    status, reasons = eligibility(fit["gates"])
    return {
        "ats_score": fit["ats_score"],
        "fit_score": fit["overall"],
        "verdict": fit["verdict"],
        "eligibility": status,
        "eligibility_reasons": reasons,
        "gates": fit["gates"],
        "dimensions": fit["dimensions"],
        "strengths": fit["strengths"],
        "gaps": fit["gaps"],
        "red_flags": fit["red_flags"],
        "recommendation": fit["recommendation"],
    }
