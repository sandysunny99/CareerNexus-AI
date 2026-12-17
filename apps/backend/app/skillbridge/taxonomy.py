"""Curated skill taxonomy and whole-term skill matching (SkillBridge ATS).

The taxonomy is a small graph: each canonical skill has aliases, a cluster
(used for the radar view), related skills (partial credit) and prerequisite
edges (used for the learning path). See ``data/taxonomy.json``.
"""

import json
import re
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

from app.services.text_match import keyword_in_text

_TAXONOMY_PATH = Path(__file__).parent / "data" / "taxonomy.json"


@dataclass(frozen=True)
class Skill:
    name: str
    aliases: tuple[str, ...]
    cluster: str
    related: tuple[str, ...]
    prereqs: tuple[str, ...]
    hours: int
    resource: str
    terms: tuple[str, ...] = field(default=())


@lru_cache(maxsize=1)
def load_taxonomy() -> dict[str, Skill]:
    """Load the built-in taxonomy merged with the custom one; keys are canonical names.

    A custom skill with the same name updates only the fields it sets, so a
    custom file can add aliases to a built-in skill or define new skills.
    """
    from app.skillbridge.datasets import custom_taxonomy_path

    raw = json.loads(_TAXONOMY_PATH.read_text(encoding="utf-8"))["skills"]
    custom_path = custom_taxonomy_path()
    if custom_path.is_file():
        try:
            custom = json.loads(custom_path.read_text(encoding="utf-8")).get(
                "skills", {}
            )
        except (OSError, ValueError):
            custom = {}
        for name, item in custom.items():
            raw[name] = {**raw.get(name, {}), **(item or {})}
    skills: dict[str, Skill] = {}
    for name, item in raw.items():
        aliases = tuple(item.get("aliases", []))
        skills[name] = Skill(
            name=name,
            aliases=aliases,
            cluster=item.get("cluster", "Other"),
            related=tuple(item.get("related", [])),
            prereqs=tuple(item.get("prereqs", [])),
            hours=int(item.get("hours", 20)),
            resource=item.get("resource", ""),
            # Longest term first so the reported surface form is the most specific.
            terms=tuple(
                sorted(
                    {name.lower(), *(a.lower() for a in aliases)},
                    key=lambda term: (-len(term), term),
                )
            ),
        )
    return skills


@lru_cache(maxsize=1)
def related_index() -> dict[str, tuple[str, ...]]:
    """Index both directions once per taxonomy, including custom links."""
    links: dict[str, set[str]] = {}
    for name, skill in load_taxonomy().items():
        for neighbor in skill.related:
            links.setdefault(name, set()).add(neighbor)
            links.setdefault(neighbor, set()).add(name)
    return {name: tuple(sorted(others)) for name, others in links.items()}


def find_skill_terms(text: str) -> dict[str, str]:
    """Return {canonical skill: surface term found} for every skill in ``text``."""
    lowered = text.lower()
    found: dict[str, str] = {}
    for skill in load_taxonomy().values():
        for term in skill.terms:
            if keyword_in_text(term, lowered):
                found[skill.name] = term
                break
    return found


def count_skill_mentions(text: str, skill_name: str) -> int:
    """Count whole-term occurrences of a skill (any alias) in ``text``."""
    skill = load_taxonomy()[skill_name]
    lowered = text.lower()
    total = 0
    for term in skill.terms:
        total += len(re.findall(rf"(?<!\w){re.escape(term)}(?!\w)", lowered))
    return total
