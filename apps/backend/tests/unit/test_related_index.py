"""Synthetic regressions for deterministic matching and custom taxonomy refresh."""

import json
from pathlib import Path

import pytest

from app.skillbridge import datasets
from app.skillbridge.resume_profile import SkillEvidence, build_profile
from app.skillbridge.scoring import MATCH_EXACT, MATCH_RELATED, _skill_match
from app.skillbridge.taxonomy import find_skill_terms, related_index


@pytest.fixture(autouse=True)
def custom(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("SKILLBRIDGE_DATA_DIR", str(tmp_path))
    datasets.reload()
    yield
    datasets.reload()


def test_equal_proficiency_prefers_stronger_evidence_and_exact_wins() -> None:
    custom = {
        "RoleX": {"related": ["AlphaX"]},
        "BetaX": {"related": ["RoleX"]},
        "GammaX": {"related": ["RoleX"]},
    }
    datasets.custom_taxonomy_path().write_text(json.dumps({"skills": custom}))
    profile = build_profile("Skills: AlphaX, BetaX")
    alpha = SkillEvidence("AlphaX", "alpha", proficiency=2)
    beta = SkillEvidence("BetaX", "beta", contexts={"projects"}, proficiency=2)
    gamma = SkillEvidence("GammaX", "gamma", contexts={"projects"}, proficiency=2)
    profile.skills = {"GammaX": gamma, "AlphaX": alpha, "BetaX": beta}
    assert _skill_match("RoleX", profile) == (MATCH_RELATED, beta)
    beta.months_since_last_use = 36
    assert _skill_match("RoleX", profile) == (MATCH_RELATED, gamma)
    exact = SkillEvidence("RoleX", "rolex")
    profile.skills["RoleX"] = exact
    assert _skill_match("RoleX", profile) == (MATCH_EXACT, exact)


def test_custom_reload_discards_old_links_and_resolves_alias_ties() -> None:
    path = datasets.custom_taxonomy_path()
    item = {"related": ["AlphaX"], "aliases": ["zulu99", "abel99"]}
    path.write_text(json.dumps({"skills": {"AX": item}}))
    assert related_index()["AlphaX"] == ("AX",)
    assert find_skill_terms("zulu99 and abel99")["AX"] == "abel99"
    path.write_text(json.dumps({"skills": {"AX": {"related": ["BetaX"]}}}))
    datasets.reload()
    assert "AlphaX" not in related_index()
    assert related_index()["BetaX"] == ("AX",)
