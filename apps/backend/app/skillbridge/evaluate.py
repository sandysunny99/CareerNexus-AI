"""Ranking evaluation over the labelled datasets (spec §5.8 evaluation harness, MVP).

For every JD that has at least one label, all dataset resumes are scored and
ranked. Metrics against the graded labels (2 strong, 1 maybe, 0 no):
NDCG@5, MRR (first strong match), Precision@3 (label ≥ 1), plus how many
adversarial resumes were flagged. Run ``uv run python -m app.skillbridge.evaluate``.
"""

import math
from typing import Any

from app.skillbridge.datasets import load_dataset
from app.skillbridge.jd_analyzer import analyse_jd
from app.skillbridge.resume_profile import build_profile
from app.skillbridge.scoring import score_resume


def ndcg_at_k(relevances: list[int], k: int) -> float:
    def dcg(rels: list[int]) -> float:
        return sum((2**r - 1) / math.log2(i + 2) for i, r in enumerate(rels[:k]))

    ideal = dcg(sorted(relevances, reverse=True))
    return dcg(relevances) / ideal if ideal else 0.0


def reciprocal_rank(relevances: list[int], threshold: int = 2) -> float:
    for i, r in enumerate(relevances):
        if r >= threshold:
            return 1 / (i + 1)
    return 0.0


def precision_at_k(relevances: list[int], k: int, threshold: int = 1) -> float:
    top = relevances[:k]
    return sum(1 for r in top if r >= threshold) / k if top else 0.0


def evaluate() -> dict[str, Any]:
    ds = load_dataset()
    profiles = {rid: build_profile(text) for rid, text in ds.resumes.items()}
    labelled_jds = sorted({jd for jd, _ in ds.labels if jd in ds.jds})
    rows: list[dict[str, Any]] = []
    for jd_id in labelled_jds:
        jd = analyse_jd(ds.jds[jd_id])
        scored = sorted(
            ((score_resume(jd, p).final_score, rid) for rid, p in profiles.items()),
            reverse=True,
        )
        rels = [ds.labels.get((jd_id, rid), 0) for _, rid in scored]
        rows.append(
            {
                "jd": jd_id,
                "title": jd.title,
                "top3": [rid for _, rid in scored[:3]],
                "ndcg@5": round(ndcg_at_k(rels, 5), 3),
                "mrr": round(reciprocal_rank(rels), 3),
                "p@3": round(precision_at_k(rels, 3), 3),
            }
        )
    flagged = 0
    adversarial = 0
    for rid, p in profiles.items():
        text = p.text.lower()
        if "ignore all previous instructions" in text or "stuff" in rid:
            adversarial += 1
            jd = analyse_jd(next(iter(ds.jds.values()))) if ds.jds else None
            if jd and score_resume(jd, p).red_flags:
                flagged += 1

    def mean(key: str) -> float:
        return round(sum(r[key] for r in rows) / len(rows), 3) if rows else 0.0

    return {
        "jds_evaluated": len(rows),
        "resumes": len(profiles),
        "labels": len(ds.labels),
        "mean": {"ndcg@5": mean("ndcg@5"), "mrr": mean("mrr"), "p@3": mean("p@3")},
        "adversarial_flagged": f"{flagged}/{adversarial}",
        "per_jd": rows,
    }


if __name__ == "__main__":
    import json

    print(json.dumps(evaluate(), indent=2))
