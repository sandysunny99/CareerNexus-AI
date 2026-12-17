"""Sample + custom datasets for SkillBridge ATS.

Layout (same for both sources):
    jds/*.txt        job descriptions (the JD corpus: demand stats, adjacent skills, job fit)
    resumes/*.txt    resumes (evaluation pool, sample loader)
    labels.csv       jd,resume,label  (2 strong, 1 maybe, 0 no; unlisted pairs = 0)
    taxonomy.json    optional {"skills": {...}} merged over the built-in taxonomy

Built-in synthetic samples live in ``data/samples``. Custom data goes in
``SKILLBRIDGE_DATA_DIR`` (default ``apps/backend/data/skillbridge``, git-ignored).
After custom data changes, :func:`reload` clears every cache so scoring adapts.
"""

import csv
import json
import os
import re
import shutil
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Any

SAMPLES_DIR = Path(__file__).parent / "data" / "samples"
_DEFAULT_CUSTOM_DIR = Path(__file__).resolve().parents[2] / "data" / "skillbridge"
_NAME_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,63}$")
MAX_CUSTOM_FILES = 500


_BACKEND_ENV_FILE = Path(__file__).resolve().parents[2] / ".env"


@lru_cache(maxsize=1)
def _env_file_values() -> dict[str, str | None]:
    """Values from apps/backend/.env (pydantic reads that file privately)."""
    from dotenv import dotenv_values

    return dict(dotenv_values(_BACKEND_ENV_FILE)) if _BACKEND_ENV_FILE.is_file() else {}


def custom_dir() -> Path:
    """Custom dataset folder: env var, then apps/backend/.env, then the default."""
    value = os.environ.get("SKILLBRIDGE_DATA_DIR") or _env_file_values().get(
        "SKILLBRIDGE_DATA_DIR"
    )
    return Path(value) if value else _DEFAULT_CUSTOM_DIR


def custom_taxonomy_path() -> Path:
    return custom_dir() / "taxonomy.json"


@dataclass
class Dataset:
    jds: dict[str, str] = field(default_factory=dict)
    resumes: dict[str, str] = field(default_factory=dict)
    labels: dict[tuple[str, str], int] = field(default_factory=dict)
    sources: dict[str, str] = field(
        default_factory=dict
    )  # item id -> "sample" | "custom"


def _read_dir(base: Path, prefix: str, source: str, ds: Dataset) -> None:
    for kind in ("jds", "resumes"):
        folder = base / kind
        if not folder.is_dir():
            continue
        for path in sorted(folder.glob("*.txt"))[:MAX_CUSTOM_FILES]:
            item_id = f"{prefix}{path.stem}"
            getattr(ds, kind)[item_id] = path.read_text(
                encoding="utf-8", errors="replace"
            )
            ds.sources[item_id] = source
    labels = base / "labels.csv"
    if labels.is_file():
        with labels.open(encoding="utf-8") as f:
            for row in csv.DictReader(f):
                try:
                    ds.labels[(f"{prefix}{row['jd']}", f"{prefix}{row['resume']}")] = (
                        int(row["label"])
                    )
                except (KeyError, ValueError):
                    continue


@lru_cache(maxsize=1)
def load_dataset() -> Dataset:
    """Samples plus custom data (custom ids are prefixed ``custom/``)."""
    ds = Dataset()
    _read_dir(SAMPLES_DIR, "", "sample", ds)
    if custom_dir().is_dir():
        _read_dir(custom_dir(), "custom/", "custom", ds)
    return ds


def jd_corpus() -> list[str]:
    return list(load_dataset().jds.values())


def reload() -> None:
    """Clear every cache that depends on datasets, so scoring adapts at once."""
    from app.skillbridge.jd_analyzer import _analyse_cached
    from app.skillbridge.taxonomy import load_taxonomy, related_index

    load_dataset.cache_clear()
    load_taxonomy.cache_clear()
    related_index.cache_clear()
    _analyse_cached.cache_clear()


def _check_name(name: str) -> str:
    slug = name.strip().lower().replace(" ", "_")
    slug = re.sub(r"\.txt$", "", slug)
    if not _NAME_RE.match(slug):
        raise ValueError("Use 1-64 letters, digits, '-' or '_' for the name.")
    return slug


def save_custom_text(kind: str, name: str, text: str) -> str:
    if kind not in ("jds", "resumes"):
        raise ValueError("kind must be 'jds' or 'resumes'")
    slug = _check_name(name)
    folder = custom_dir() / kind
    folder.mkdir(parents=True, exist_ok=True)
    if len(list(folder.glob("*.txt"))) >= MAX_CUSTOM_FILES:
        raise ValueError(f"At most {MAX_CUSTOM_FILES} custom files per kind.")
    (folder / f"{slug}.txt").write_text(text, encoding="utf-8")
    reload()
    return f"custom/{slug}"


def save_custom_label(jd: str, resume: str, label: int) -> None:
    if label not in (0, 1, 2):
        raise ValueError("label must be 0, 1 or 2")
    jd_slug, resume_slug = (
        _check_name(jd.removeprefix("custom/")),
        _check_name(resume.removeprefix("custom/")),
    )
    path = custom_dir() / "labels.csv"
    path.parent.mkdir(parents=True, exist_ok=True)
    rows: dict[tuple[str, str], int] = {}
    if path.is_file():
        with path.open(encoding="utf-8") as f:
            for row in csv.DictReader(f):
                rows[(row["jd"], row["resume"])] = int(row["label"])
    rows[(jd_slug, resume_slug)] = label
    with path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["jd", "resume", "label"])
        for (j, r), lab in sorted(rows.items()):
            writer.writerow([j, r, lab])
    reload()


_TAXONOMY_FIELDS = {
    "aliases": list,
    "cluster": str,
    "related": list,
    "prereqs": list,
    "hours": int,
    "resource": str,
}


def validate_custom_skills(skills: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """Keep only known fields with the right types; raise on bad input."""
    if not isinstance(skills, dict) or not skills:
        raise ValueError(
            "Send {'skills': {'Skill name': {...}}} with at least one skill."
        )
    clean: dict[str, dict[str, Any]] = {}
    for name, item in skills.items():
        if not isinstance(name, str) or not name.strip() or len(name) > 60:
            raise ValueError("Skill names must be 1-60 characters.")
        item = item or {}
        if not isinstance(item, dict):
            raise ValueError(f"'{name}' must map to an object.")
        out: dict[str, Any] = {}
        for key, typ in _TAXONOMY_FIELDS.items():
            if key in item:
                value = item[key]
                if typ is list:
                    if not isinstance(value, list) or not all(
                        isinstance(v, str) for v in value
                    ):
                        raise ValueError(f"'{name}.{key}' must be a list of strings.")
                elif not isinstance(value, typ):
                    raise ValueError(f"'{name}.{key}' must be {typ.__name__}.")
                out[key] = value
        clean[name.strip()] = out
    return clean


def save_custom_taxonomy(skills: dict[str, Any]) -> int:
    """Merge skills into the custom taxonomy file; returns its skill count."""
    clean = validate_custom_skills(skills)
    path = custom_taxonomy_path()
    existing: dict[str, Any] = {}
    if path.is_file():
        existing = json.loads(path.read_text(encoding="utf-8")).get("skills", {})
    existing.update(clean)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"skills": existing}, indent=2), encoding="utf-8")
    reload()
    return len(existing)


def clear_custom() -> None:
    """Delete all custom datasets (samples are untouched)."""
    base = custom_dir()
    for name in ("jds", "resumes"):
        shutil.rmtree(base / name, ignore_errors=True)
    for name in ("labels.csv", "taxonomy.json"):
        (base / name).unlink(missing_ok=True)
    reload()


def dataset_summary() -> dict[str, Any]:
    from app.skillbridge.taxonomy import load_taxonomy

    ds = load_dataset()
    custom_skills = 0
    if custom_taxonomy_path().is_file():
        custom_skills = len(
            json.loads(custom_taxonomy_path().read_text(encoding="utf-8")).get(
                "skills", {}
            )
        )

    def count(kind: dict[str, str], source: str) -> int:
        return sum(1 for k in kind if ds.sources.get(k) == source)

    return {
        "jds": {"sample": count(ds.jds, "sample"), "custom": count(ds.jds, "custom")},
        "resumes": {
            "sample": count(ds.resumes, "sample"),
            "custom": count(ds.resumes, "custom"),
        },
        "labels": len(ds.labels),
        "taxonomy_skills": len(load_taxonomy()),
        "custom_taxonomy_skills": custom_skills,
        "custom_dir_is_default": custom_dir() == _DEFAULT_CUSTOM_DIR,
    }
