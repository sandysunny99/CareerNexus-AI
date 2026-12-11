"""Recruiter mode: rank many resumes against one JD (spec §5.7, MVP).

Ranking key: gate status (pass, unknown, fail), then S_final. Near-duplicate
resumes are flagged with Jaccard similarity over word 5-gram shingles ≥ 0.9
(exact Jaccard; a MinHash LSH swap-in is only needed for big pools).
"""

import csv
import io
import re
from collections import Counter
from typing import Any

from app.skillbridge.jd_analyzer import JDAnalysis
from app.skillbridge.resume_profile import build_profile, redact_pii
from app.skillbridge.scoring import score_resume

DUPLICATE_THRESHOLD = 0.9
_GATE_ORDER = {"pass": 0, "unknown": 1, "fail": 2}


def shingles(text: str, k: int = 5) -> set[str]:
    words = re.findall(r"\w+", text.lower())
    if len(words) < k:
        return {" ".join(words)} if words else set()
    return {" ".join(words[i : i + k]) for i in range(len(words) - k + 1)}


def jaccard(a: set[str], b: set[str]) -> float:
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


def rank_candidates(
    jd: JDAnalysis,
    candidates: list[tuple[str, str]],
    *,
    blind: bool = True,
    weight_overrides: dict[str, float] | None = None,
) -> dict[str, Any]:
    """Score and rank ``candidates`` [(label, resume_text)] for one JD."""
    rows: list[dict[str, Any]] = []
    sh = [shingles(text) for _, text in candidates]
    names = [
        f"Candidate {i + 1}" if blind else label
        for i, (label, _) in enumerate(candidates)
    ]
    for idx, (label, text) in enumerate(candidates):
        profile = build_profile(text)
        result = score_resume(jd, profile, weight_overrides=weight_overrides)
        duplicates = [
            names[j]
            for j in range(len(candidates))
            if j != idx and jaccard(sh[idx], sh[j]) >= DUPLICATE_THRESHOLD
        ]
        preview = redact_pii(text) if blind else text
        rows.append(
            {
                "candidate": names[idx],
                "source_label": label,
                "score": result.final_score,
                "gate_status": result.gate_status,
                "gate": [g.__dict__ for g in result.gate],
                "components": result.components,
                "missing_required": result.missing_required,
                "matched_required": [
                    m["skill"] for m in result.matched_skills if m["required"]
                ],
                "red_flags": result.red_flags,
                "possible_duplicates": duplicates,
                "experience_years": profile.experience_years,
                "preview": preview[:400],
            }
        )
    rows.sort(key=lambda r: (_GATE_ORDER[r["gate_status"]], -r["score"]))
    for rank, row in enumerate(rows, start=1):
        row["rank"] = rank
    return {
        "jd_title": jd.title,
        "count": len(rows),
        "candidates": rows,
        "analytics": pool_analytics(rows),
    }


def pool_analytics(rows: list[dict[str, Any]]) -> dict[str, Any]:
    histogram = Counter(min(int(r["score"] // 10) * 10, 90) for r in rows)
    missing = Counter(s for r in rows for s in r["missing_required"])
    return {
        "score_histogram": {
            f"{b}-{b + 9 if b < 90 else 100}": histogram.get(b, 0)
            for b in range(0, 100, 10)
        },
        "most_common_missing": missing.most_common(10),
        "gate": Counter(r["gate_status"] for r in rows),
        "mean_score": round(sum(r["score"] for r in rows) / len(rows), 1)
        if rows
        else 0.0,
    }


def to_csv(ranking: dict[str, Any]) -> str:
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(
        [
            "rank",
            "candidate",
            "score",
            "gate_status",
            "missing_required",
            "red_flags",
            "duplicates",
        ]
    )
    for r in ranking["candidates"]:
        writer.writerow(
            [
                r["rank"],
                r["candidate"],
                r["score"],
                r["gate_status"],
                "; ".join(r["missing_required"]),
                "; ".join(r["red_flags"]),
                "; ".join(r["possible_duplicates"]),
            ]
        )
    return buf.getvalue()
