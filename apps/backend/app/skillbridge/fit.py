"""Job fit evaluation against the whole profile (SkillBridge ATS).

Adapted from the job-evaluation framework in ai-job-search-dev/ai-job-search
(MIT; ideas and weights, re-implemented as deterministic code):

  gates (run before scoring; a FAIL means "don't apply"):
    eligibility  citizenship / permanent residency / clearance / work permit
    language     languages the posting requires vs the profile (PASS/FLAG/FAIL)
    location     on-site/hybrid city vs preferred locations, remote, relocation
    deal-breaker any preference deal-breaker phrase found in the posting
  dimensions (0-100, None when not evaluable), weights 30/25/15/30:
    technical    ATS v2 required / keyword / preferred coverage
    experience   ATS v2 experience, title and education
    work style   overlap of preferred work-style words with the posting
    career       target roles vs the posting title, plus seniority fit
  verdict thresholds: Strong 75+, Good 60+, Moderate 45+, Weak 30+, else Poor.
"""

import re
from typing import Any

from app.skillbridge.jd_analyzer import JDAnalysis, analyse_jd
from app.skillbridge.resume_profile import build_profile
from app.skillbridge.scoring import score_resume

WEIGHTS = {"technical": 0.30, "experience": 0.25, "work_style": 0.15, "career": 0.30}
VERDICTS = (
    (75, "Strong fit"),
    (60, "Good fit"),
    (45, "Moderate fit"),
    (30, "Weak fit"),
    (0, "Poor fit"),
)

LANGUAGES = (
    "english", "german", "french", "spanish", "portuguese", "italian", "dutch", "danish", "swedish",
    "norwegian", "finnish", "polish", "russian", "japanese", "korean", "mandarin", "chinese", "cantonese",
    "hindi", "tamil", "telugu", "kannada", "malayalam", "marathi", "bengali", "arabic", "turkish",
)  # fmt: skip
_LEVEL_WORDS = {
    "native": 5, "mother tongue": 5, "c2": 5, "bilingual": 5,
    "fluent": 4, "c1": 4, "excellent": 4, "advanced": 4,
    "business": 3, "professional": 3, "b2": 3, "good": 3, "working": 3,
    "conversational": 2, "b1": 2, "intermediate": 2,
    "basic": 1, "a2": 1, "a1": 1, "beginner": 1,
}  # fmt: skip
_LANG_RE = re.compile(r"\b(" + "|".join(LANGUAGES) + r")\b", re.IGNORECASE)
_HARD_ELIGIBILITY = re.compile(
    r"(must be (an? )?(\w+ )?(citizen|national)|citizenship (is )?required|permanent resid\w*|"
    r"\bPR required|security clearance|\bclearance required)",
    re.IGNORECASE,
)
_SOFT_ELIGIBILITY = re.compile(
    r"(eligible to work in [\w .]+|work (permit|authori[sz]ation) (for|in) [\w .]+|right to work in [\w .]+|"
    r"no (visa )?sponsorship|without (visa )?sponsorship)",
    re.IGNORECASE,
)
_ONSITE_RE = re.compile(r"\b(on-?site|in[- ]office|hybrid)\b", re.IGNORECASE)
_REMOTE_RE = re.compile(r"\bremote\b", re.IGNORECASE)
_LOCATION_LINE = re.compile(r"(?:location|based in)\s*:?\s*([^\n.]+)", re.IGNORECASE)


def _level(text: str) -> int | None:
    lowered = text.lower()
    found = [
        lvl
        for word, lvl in _LEVEL_WORDS.items()
        if re.search(rf"\b{re.escape(word)}\b", lowered)
    ]
    return max(found) if found else None


def language_gate(jd_text: str, prefs: dict[str, Any]) -> dict[str, Any]:
    requirements: list[tuple[str, int, str]] = []
    for line in jd_text.splitlines():
        for m in _LANG_RE.finditer(line):
            lang = m.group(1).lower()
            if lang == "english" and not re.search(
                r"(fluent|native|c1|c2|business|professional|excellent)", line, re.I
            ):
                continue  # plain "English" mentions are usually the posting's own language
            requirements.append((lang, _level(line) or 3, line.strip(" -*•")))
    if not requirements:
        return {
            "gate": "language",
            "status": "pass",
            "detail": "No language requirement found.",
        }
    have = {
        str(x.get("name", "")).lower(): _level(str(x.get("level", ""))) or 3
        for x in prefs.get("languages", [])
    }
    if not have:
        return {
            "gate": "language",
            "status": "unknown",
            "detail": "The posting asks for: "
            + "; ".join(r[2] for r in requirements)
            + ". Add your languages to the profile.",
        }
    status, notes = "pass", []
    for lang, need, line in requirements:
        if lang not in have:
            status = "fail"
            notes.append(
                f"{lang.title()} is required (“{line}”) and isn't in your profile."
            )
        elif have[lang] < need:
            status = "flag" if status != "fail" else status
            notes.append(
                f"{lang.title()}: the posting's bar (“{line}”) may be above your level."
            )
    return {
        "gate": "language",
        "status": status,
        "detail": " ".join(notes) or "Your languages cover the posting.",
    }


def eligibility_gate(jd_text: str, prefs: dict[str, Any]) -> dict[str, Any]:
    hard = _HARD_ELIGIBILITY.search(jd_text)
    soft = _SOFT_ELIGIBILITY.search(jd_text)
    match = hard or soft
    if not match:
        return {
            "gate": "eligibility",
            "status": "pass",
            "detail": "No citizenship or work-permit condition found.",
        }
    line = next(
        (ln.strip(" -*•") for ln in jd_text.splitlines() if match.group(0) in ln),
        match.group(0),
    )
    auth = [a.lower() for a in prefs.get("work_authorization", [])]
    if any(a and a in line.lower() for a in auth):
        return {
            "gate": "eligibility",
            "status": "pass",
            "detail": f"“{line}”: covered by your work authorisation.",
        }
    if not auth:
        return {
            "gate": "eligibility",
            "status": "unknown",
            "detail": f"“{line}”. Add your work authorisation to the profile.",
        }
    return {
        "gate": "eligibility",
        "status": "fail" if hard else "flag",
        "detail": f"“{line}” isn't covered by your work authorisation ({', '.join(prefs['work_authorization'])}).",
    }


def location_gate(jd_text: str, prefs: dict[str, Any]) -> dict[str, Any]:
    onsite = _ONSITE_RE.search(jd_text)
    remote = _REMOTE_RE.search(jd_text)
    loc_match = _LOCATION_LINE.search(jd_text)
    place = loc_match.group(1).strip() if loc_match else ""
    if remote and not onsite:
        ok = prefs.get("open_to_remote", True)
        return {
            "gate": "location",
            "status": "pass" if ok else "flag",
            "detail": "Remote role."
            + ("" if ok else " You prefer not to work remotely."),
        }
    locations = [x.lower() for x in prefs.get("locations", [])]
    if not place:
        return {
            "gate": "location",
            "status": "unknown",
            "detail": "The posting doesn't say where the job is.",
        }
    if any(x and x in place.lower() for x in locations):
        return {
            "gate": "location",
            "status": "pass",
            "detail": f"{place}: one of your locations.",
        }
    if prefs.get("open_to_relocation"):
        return {
            "gate": "location",
            "status": "flag",
            "detail": f"{place}: needs relocation, which you're open to.",
        }
    if not locations:
        return {
            "gate": "location",
            "status": "unknown",
            "detail": f"{place}. Add your preferred locations to the profile.",
        }
    return {
        "gate": "location",
        "status": "fail",
        "detail": f"{place} isn't one of your locations and you're not open to relocation.",
    }


def deal_breaker_gate(jd_text: str, prefs: dict[str, Any]) -> dict[str, Any]:
    hits = [
        d
        for d in prefs.get("deal_breakers", [])
        if d and re.search(rf"\b{re.escape(d)}\b", jd_text, re.I)
    ]
    if hits:
        return {
            "gate": "deal-breaker",
            "status": "fail",
            "detail": "The posting mentions: " + ", ".join(hits),
        }
    return {
        "gate": "deal-breaker",
        "status": "pass",
        "detail": "None of your deal-breakers appear.",
    }


def _mean(values: list[tuple[float | None, float]]) -> float | None:
    usable = [(v, w) for v, w in values if v is not None]
    total = sum(w for _, w in usable)
    return round(sum(v * w for v, w in usable) / total, 1) if total else None


def _career(jd: JDAnalysis, prefs: dict[str, Any], years: float) -> float | None:
    roles = [r.lower() for r in prefs.get("target_roles", []) if r.strip()]
    title_tokens = set(re.findall(r"[a-z+#]+", jd.title.lower())) - {
        "and",
        "of",
        "the",
        "senior",
        "junior",
        "sr",
        "jr",
        "lead",
    }
    role_score = None
    if roles and title_tokens:
        role_score = max(
            100
            * len(title_tokens & set(re.findall(r"[a-z+#]+", r)))
            / len(title_tokens)
            for r in roles
        )
    expected = {"entry": (0, 2), "mid": (2, 6), "senior": (5, 40)}[jd.seniority]
    if expected[0] <= years <= expected[1]:
        seniority = 100.0
    elif years < expected[0]:
        seniority = max(0.0, 100 - 35 * (expected[0] - years))
    else:
        seniority = 70.0  # over-qualified: still possible, worth a look
    return (
        _mean([(role_score, 0.6), (seniority, 0.4)]) if role_score is not None else None
    )


def evaluate_fit(
    jd_text: str, profile_text: str, prefs: dict[str, Any]
) -> dict[str, Any]:
    jd = analyse_jd(jd_text)
    profile = build_profile(profile_text)
    ats = score_resume(jd, profile)
    c = ats.components
    style_words = [w for w in prefs.get("work_style", []) if w.strip()]
    style = (
        round(
            100
            * sum(
                1
                for w in style_words
                if re.search(rf"\b{re.escape(w)}\b", jd_text, re.I)
            )
            / len(style_words),
            1,
        )
        if style_words
        else None
    )
    dims = {
        "technical": _mean([(c["req"], 0.6), (c["kw"], 0.25), (c["pref"], 0.15)]),
        "experience": _mean([(c["exp"], 0.6), (c["title"], 0.2), (c["edu"], 0.2)]),
        "work_style": style,
        "career": _career(jd, prefs, profile.experience_years),
    }
    overall = _mean([(dims[k], w) for k, w in WEIGHTS.items()]) or 0.0
    gates = [
        eligibility_gate(jd_text, prefs),
        language_gate(jd_text, prefs),
        location_gate(jd_text, prefs),
        deal_breaker_gate(jd_text, prefs),
    ]
    blocked = [g for g in gates if g["status"] == "fail"]
    verdict = next(label for threshold, label in VERDICTS if overall >= threshold)
    if blocked:
        recommendation = "Don't apply: " + " ".join(g["detail"] for g in blocked)
    elif overall >= 60:
        recommendation = "Apply, and tailor the resume to the gaps below."
    elif overall >= 45:
        recommendation = "Worth considering: address the gaps in your cover letter."
    else:
        recommendation = "Probably skip, unless there's a strategic reason."
    return {
        "title": jd.title,
        "seniority": jd.seniority,
        "overall": overall,
        "verdict": "Not eligible" if blocked else verdict,
        "recommendation": recommendation,
        "gates": gates,
        "dimensions": dims,
        "weights": WEIGHTS,
        "ats_score": ats.final_score,
        "strengths": [m["skill"] for m in ats.matched_skills if m["required"]][:8],
        "gaps": ats.missing_required + ats.missing_preferred,
        "red_flags": ats.red_flags,
    }
