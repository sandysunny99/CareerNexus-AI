"""Check third-party licences against a reviewed allowlist.

Usage:
  (from apps/backend) uv run python ../../scripts/check_licenses.py python
  python scripts/check_licenses.py npm apps/frontend/package-lock.json

Each dependency's licence (PEP 639 License-Expression, then the License field,
then trove classifiers; for npm the "license" field in package-lock.json) must
be a reviewed SPDX expression in compliance/license-policy.json, or the package
must have a recorded exception there. Anything unknown fails the check, so a new
dependency always gets a human look before it ships.
"""

from __future__ import annotations

import json
import re
import sys
from importlib import metadata
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
POLICY = json.loads((ROOT / "compliance" / "license-policy.json").read_text())

CLASSIFIER_MAP = {
    "MIT License": "MIT",
    "Apache Software License": "Apache-2.0",
    "BSD License": "BSD-3-Clause",
    "Python Software Foundation License": "PSF-2.0",
    "Mozilla Public License 2.0 (MPL 2.0)": "MPL-2.0",
    "ISC License (ISCL)": "ISC",
    "The Unlicense (Unlicense)": "Unlicense",
}

# Free-text ``License:`` values that name exactly one SPDX licence. Matched
# case-insensitively after folding spaces; anything else is reported as is.
FREE_TEXT_MAP = {
    "apache 2.0": "Apache-2.0",
    "apache-2.0": "Apache-2.0",
    "apache license 2.0": "Apache-2.0",
    "apache license, version 2.0": "Apache-2.0",
    "apache license version 2.0": "Apache-2.0",
    "apache software license 2.0": "Apache-2.0",
    "3-clause bsd license": "BSD-3-Clause",
    "bsd 3-clause license": "BSD-3-Clause",
    "bsd-3-clause license": "BSD-3-Clause",
    "bsd 3-clause": "BSD-3-Clause",
}


def _free_text_license(raw: str) -> str:
    """Map a one-line free-text licence to SPDX when it names exactly one."""
    folded = " ".join(raw.split()).lower()
    return FREE_TEXT_MAP.get(folded, raw)


def _python_license(dist: metadata.Distribution) -> str:
    meta = dist.metadata
    expr = meta.get("License-Expression")
    if expr:
        return expr.strip()
    classifiers = [
        c.split(" :: ")[-1]
        for c in meta.get_all("Classifier") or []
        if c.startswith("License :: OSI Approved ::")
    ]
    mapped = sorted({CLASSIFIER_MAP.get(c, c) for c in classifiers})
    if mapped:
        return " OR ".join(mapped)
    raw = (meta.get("License") or "").strip()
    if raw and len(raw) < 60 and "\n" not in raw:
        return _free_text_license(raw)
    if raw.startswith("MIT License") or "Permission is hereby granted, free of charge" in raw:
        return "MIT"
    return "UNKNOWN"


def _allowed(expression: str) -> bool:
    allowed = set(POLICY["allowed"])
    if expression in allowed:
        return True
    # Accept an OR expression when any branch is allowed, and an AND expression
    # when every part is allowed.
    expr = expression.strip("() ")
    if " OR " in expr:
        return any(_allowed(part) for part in re.split(r"\s+OR\s+", expr))
    if " AND " in expr:
        return all(_allowed(part) for part in re.split(r"\s+AND\s+", expr))
    return False


def _check(entries: list[tuple[str, str, str]], ecosystem: str) -> int:
    exceptions = POLICY["exceptions"].get(ecosystem, {})
    failures = []
    for name, version, lic in sorted(entries):
        if name in exceptions:
            continue
        if not _allowed(lic):
            failures.append(f"  {name} {version}: {lic}")
    print(f"{ecosystem}: {len(entries)} packages checked, {len(failures)} not allowed")
    if failures:
        print("Review these and add them to compliance/license-policy.json only if acceptable:")
        print("\n".join(failures))
    return 1 if failures else 0


def check_python() -> int:
    skip = {"careernexus-backend"}
    entries = []
    for dist in metadata.distributions():
        name = dist.metadata["Name"]
        if not name or name.lower() in skip:
            continue
        entries.append((name.lower(), dist.version, _python_license(dist)))
    return _check(entries, "python")


def check_npm(lock_path: str) -> int:
    lock = json.loads(Path(lock_path).read_text())
    entries = []
    for path, pkg in lock.get("packages", {}).items():
        if not path or pkg.get("dev") or pkg.get("link"):
            continue
        name = path.split("node_modules/")[-1]
        lic = pkg.get("license") or "UNKNOWN"
        if isinstance(lic, dict):
            lic = lic.get("type", "UNKNOWN")
        entries.append((name, pkg.get("version", "?"), lic))
    return _check(entries, "npm")


if __name__ == "__main__":
    if len(sys.argv) >= 2 and sys.argv[1] == "python":
        sys.exit(check_python())
    if len(sys.argv) >= 3 and sys.argv[1] == "npm":
        sys.exit(check_npm(sys.argv[2]))
    print(__doc__)
    sys.exit(2)
