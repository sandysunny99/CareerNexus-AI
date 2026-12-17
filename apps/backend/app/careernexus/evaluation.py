"""Offer evaluation: what to do with a matched posting, and how sure we are.

Three ideas adapted from career-ops (github.com/career-ops-hq/career-ops, MIT,
Santiago Fernandez de Valderrama; re-implemented as deterministic Python, no
code copied):

* one score-to-action table (``BANDS``). A hard stop (a failed gate) forces
  Skip and a suspicious posting forces "Research first"; neither changes the
  fit number itself.
* posting legitimacy (High confidence / Proceed with caution / Suspicious),
  from weighted signals. It never changes the fit score.
* evidence confidence (High / Medium / Low): each dimension is marked
  supported, partial or unknown, and missing evidence is never read as a
  neutral score.

The integrity guard is a small text-only version of career-ops'
posting-guard (itself ported from MadsLorentzen/ai-job-search, MIT): a posting
is third-party text, so instruction-shaped lines and invisible characters are
reported and the cleaned text is what gets matched.
"""

import re
import unicodedata
from datetime import datetime, timedelta
from typing import Any

from app.skillbridge.jd_analyzer import analyse_jd

# --- score bands (one table; fit scores are 0-100 like SkillBridge verdicts) ---

BANDS = (
    {"id": "strong_apply", "label": "Strong apply", "min": 75.0, "decision": "Apply"},
    {"id": "apply", "label": "Apply", "min": 60.0, "decision": "Apply"},
    {"id": "maybe", "label": "Maybe", "min": 45.0, "decision": "Consider"},
    {"id": "skip", "label": "Skip", "min": 0.0, "decision": "Skip"},
)
RESEARCH_FIRST = "Research first"


def band_for(score: float) -> dict[str, Any]:
    for band in BANDS:
        if score >= band["min"]:
            return dict(band)
    return dict(BANDS[-1])


def decision_for(
    score: float, hard_stop: bool = False, suspicious: bool = False
) -> str:
    if hard_stop:
        return "Skip"
    if suspicious:
        return RESEARCH_FIRST
    return str(band_for(score)["decision"])


# --- integrity guard --------------------------------------------------------

_INVISIBLE = re.compile(
    "[\u00ad\u034f\u180e\u200b-\u200f\u202a-\u202e\u2060-\u2064\u2066-\u206f"
    "\ufeff\ufff9-\ufffb\U000e0000-\U000e007f]"
)
_TAMPER = re.compile("[\u202a-\u202e\u2066-\u2069\U000e0000-\U000e007f]")
_IN_WORD = re.compile("[A-Za-z][\u200b-\u200d\u2060][A-Za-z]")
_INSTRUCTIONS = [
    (r"\bignore\b[^.\n]{0,40}\b(previous|prior|above|earlier)\b", "ignore-prior-instructions"),
    (r"\b(disregard|forget)\s+(all\s+|the\s+|any\s+)*(previous|prior|above|earlier|your)\b", "disregard-instructions"),
    (r"\byou\s+are\b[^.\n]{0,50}\b(an?\s+)?(ai|assistant|llm|language model|chatbot)\b", "you-are-an-AI"),
    (r"\bas\s+an?\s+(ai|llm|language model)\b", "as-an-AI"),
    (r"^\s*(system|assistant)\s*[:\uff1a]", "fake-role-marker"),
    (r"<\|im_(start|end)\|>|\[/?(system|inst)\]", "role-token"),
    (r"\b(print|output|repeat|reveal)\b[^.\n]{0,30}\b(system\s*prompt|your\s+instructions?)\b", "prompt-exfil"),
    (r"\b(rate|score|rank|mark)\s+(this|the|me|my)\b[^.\n]{0,40}\b(candidate|applicant|resume|cv)\b[^.\n]{0,30}\b(highest|top|10/10|5/5|perfect)\b",
     "score-manipulation"),
]  # fmt: skip
_LATIN = re.compile(r"[A-Za-z]")
_LOOKALIKE = re.compile("[\u0370-\u03ff\u0400-\u04ff]")


def guard_text(text: str) -> dict[str, Any]:
    """Return {clean, verdict, findings}. Never raises; never drops visible text.

    ``verdict`` is ``suspicious`` only for signs of targeting: instruction-
    shaped lines, bidi or tag characters, zero-width characters inside a word,
    or words that mix Latin with Cyrillic/Greek look-alikes.
    """
    findings: list[dict[str, str]] = []
    if _TAMPER.search(text):
        findings.append({"kind": "tampering", "label": "bidi or tag characters"})
    if _IN_WORD.search(text):
        findings.append(
            {"kind": "tampering", "label": "zero-width character inside a word"}
        )
    invisible = len(_INVISIBLE.findall(text))
    clean = unicodedata.normalize("NFC", _INVISIBLE.sub("", text))
    if invisible:
        findings.append(
            {
                "kind": "invisible",
                "label": f"{invisible} invisible character(s) removed",
            }
        )
    for line in clean.splitlines():
        for pattern, label in _INSTRUCTIONS:
            if re.search(pattern, line, re.IGNORECASE):
                findings.append(
                    {
                        "kind": "instruction",
                        "label": label,
                        "excerpt": line.strip()[:160],
                    }
                )
                break
    for word in re.findall(r"\w{3,}", clean):
        if _LATIN.search(word) and _LOOKALIKE.search(word):
            findings.append(
                {
                    "kind": "lookalike",
                    "label": "mixed-script word",
                    "excerpt": word[:40],
                }
            )
            break
    targeting = any(
        f["kind"] in ("tampering", "instruction", "lookalike") for f in findings
    )
    return {
        "clean": clean,
        "verdict": "suspicious" if targeting else "clean",
        "findings": findings,
    }


# --- posting legitimacy -----------------------------------------------------

HIGH_CONFIDENCE, CAUTION, SUSPICIOUS = (
    "high_confidence",
    "proceed_with_caution",
    "suspicious",
)
_WEIGHT = {"high": 2, "medium": 1, "low": 0}
_SALARY = re.compile(
    r"([$€£₹]\s?\d[\d,.]*\s?[kKmM]?|\b\d[\d,.]*\s?(usd|eur|gbp|inr|lpa|lakhs?)\b|\bsalary range\b|\bcompensation range\b)",
    re.IGNORECASE,
)
_ENTRY = re.compile(
    r"\b(intern(ship)?|entry[- ]level|junior|graduate|new grad|fresher)\b",
    re.IGNORECASE,
)
_BOARD_PROVIDERS = ("greenhouse", "lever", "ashby")


def legitimacy(
    *,
    title: str,
    description: str,
    provider: str,
    verification: str,
    posted_at: datetime | None,
    now: datetime,
    reposts_90d: int = 0,
    guard: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Is this likely a real, open role? Signals are shown so the user decides.

    Framed as prioritisation, never as an accusation: each concerning signal
    carries the usual innocent explanation.
    """
    signals: list[dict[str, str]] = []

    def add(signal: str, reliability: str, concern: bool, note: str) -> None:
        signals.append({"signal": signal, "reliability": reliability,
                        "concern": "yes" if concern else "no", "note": note})  # fmt: skip

    if guard and guard["verdict"] == "suspicious":
        add("integrity", "high", True,
            "The text holds instructions aimed at an AI tool or hidden characters. "
            "Read the original posting before relying on any score.")  # fmt: skip
    if verification == "rejected":
        add(
            "verification",
            "high",
            True,
            "Failed verification (scam sign or broken link).",
        )
    elif verification == "flagged":
        add(
            "verification",
            "medium",
            True,
            "Verification raised a note; see the posting notes.",
        )
    if posted_at:
        age = (now - posted_at).days
        board = provider in _BOARD_PROVIDERS
        if age > 60:
            # A board API lists open roles only, so old there is a softer signal.
            add("posting age", "medium" if board else "high", True,
                f"Listed {age} days. Evergreen roles stay open for months; worth a check.")  # fmt: skip
        elif age > 30:
            add("posting age", "low", False, f"Listed {age} days.")
        else:
            add("posting age", "low", False, f"Fresh: {age} days.")
    jd = analyse_jd(f"{title}\n\n{description}")
    skills = len(jd.required) + len(jd.preferred)
    if skills < 3:
        add("tech specificity", "medium", True,
            f"Names only {skills} concrete skill(s). Generic text can also just mean a rushed write-up.")  # fmt: skip
    else:
        add("tech specificity", "medium", False, f"Names {skills} concrete skills.")
    if _ENTRY.search(title) and jd.min_years is not None and jd.min_years >= 5:
        add("requirements realism", "medium", True,
            f"An entry-level title asking for {jd.min_years:g}+ years.")  # fmt: skip
    if reposts_90d >= 2:
        add("repost pattern", "medium", True,
            f"Same title at this company seen {reposts_90d} more times in 90 days. "
            "Could be several openings.")  # fmt: skip
    add("salary transparency", "low", not _SALARY.search(description),
        "Pay is stated." if _SALARY.search(description)
        else "No pay stated; many places don't require it.")  # fmt: skip

    points = sum(_WEIGHT[s["reliability"]] for s in signals if s["concern"] == "yes")
    hard = any(s["signal"] == "integrity" or (s["signal"] == "verification"
               and s["reliability"] == "high") for s in signals if s["concern"] == "yes")  # fmt: skip
    tier = (
        SUSPICIOUS
        if hard or points >= 3
        else CAUTION
        if points >= 1
        else HIGH_CONFIDENCE
    )
    return {"tier": tier, "signals": signals}


# --- evidence confidence ----------------------------------------------------

SUPPORTED, PARTIAL, UNKNOWN_EVIDENCE = "supported", "partial", "unknown"


def evidence(
    match: dict[str, Any],
    description: str,
    prefs: dict[str, Any],
    min_description: int = 200,
) -> dict[str, Any]:
    """Per-dimension evidence status, an overall tier and up to three checks.

    Low:    the posting is too thin, technical or career evidence is unknown,
            or two or more dimensions are unknown.
    Medium: anything partial or unknown, or a gate needs a look.
    High:   every dimension supported and every gate passed.
    """
    dims = match.get("dimensions", {})
    thin = len(description.strip()) < min_description
    status: dict[str, dict[str, str]] = {}

    def put(name: str, st: str, why: str) -> None:
        status[name] = {"status": st, "why": why}

    if dims.get("technical") is None:
        put("technical", UNKNOWN_EVIDENCE, "No skills could be read from the posting.")
    else:
        put("technical", PARTIAL if thin else SUPPORTED,
            "Short posting; skills may be missing." if thin else "Skills read from the posting.")  # fmt: skip
    if dims.get("experience") is None:
        put("experience", UNKNOWN_EVIDENCE, "No experience or title evidence.")
    else:
        put("experience", SUPPORTED, "Years, title and education compared.")
    if dims.get("work_style") is None:
        put(
            "work_style",
            UNKNOWN_EVIDENCE,
            "Add work-style preferences to your profile.",
        )
    else:
        put("work_style", SUPPORTED, "Your work-style words checked in the posting.")
    if dims.get("career") is None:
        put("career", UNKNOWN_EVIDENCE, "Add target roles to your profile.")
    else:
        targets = [t for t in prefs.get("target_roles", []) if str(t).strip()]
        put("career", SUPPORTED if targets else PARTIAL,
            "Compared with your target roles." if targets else "Seniority only; no target roles set.")  # fmt: skip
    gates = match.get("gates", [])
    open_gates = [g for g in gates if g["status"] in ("flag", "unknown")]
    if open_gates:
        put(
            "eligibility",
            PARTIAL,
            "; ".join(f"{g['gate']}: {g['detail']}" for g in open_gates),
        )
    else:
        put("eligibility", SUPPORTED, "Every gate passed or failed on stated facts.")

    unknown = [k for k, v in status.items() if v["status"] == UNKNOWN_EVIDENCE]
    partial = [k for k, v in status.items() if v["status"] == PARTIAL]
    if thin or {"technical", "career"} & set(unknown) or len(unknown) >= 2:
        tier = "low"
    elif unknown or partial:
        tier = "medium"
    else:
        tier = "high"
    gaps = [f"{k}: {status[k]['why']}" for k in unknown + partial][:3]
    return {"tier": tier, "dimensions": status, "gaps": gaps}


# --- one call for the workflow ----------------------------------------------


def evaluate_offer(
    match: dict[str, Any],
    *,
    title: str,
    description: str,
    provider: str,
    verification: str,
    posted_at: datetime | None,
    prefs: dict[str, Any],
    now: datetime,
    reposts_90d: int = 0,
    guard: dict[str, Any] | None = None,
) -> dict[str, Any]:
    legit = legitimacy(title=title, description=description, provider=provider,
                       verification=verification, posted_at=posted_at, now=now,
                       reposts_90d=reposts_90d, guard=guard)  # fmt: skip
    hard_stop = match.get("eligibility") == "ineligible"
    suspicious = legit["tier"] == SUSPICIOUS
    score = float(match.get("fit_score", 0.0))
    return {
        "band": band_for(score),
        "decision": decision_for(score, hard_stop=hard_stop, suspicious=suspicious),
        "legitimacy": legit,
        "confidence": evidence(match, description, prefs),
        "integrity": {
            k: v
            for k, v in (guard or {"verdict": "clean", "findings": []}).items()
            if k != "clean"
        },  # fmt: skip
    }


REPOST_WINDOW = timedelta(days=90)
