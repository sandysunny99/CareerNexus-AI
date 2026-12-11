# Licence matrix

Project licence: **Apache-2.0** (`LICENSE`). Changing it needs the owner's explicit approval.
Enforced by `scripts/check_licenses.py` against `compliance/license-policy.json` in CI (`.github/workflows/ci.yml`).
Last full check: 2026-12-11 — Python 108 packages, npm 161 production packages, **0 outside policy**.

## Integration policy

| Licence | Policy |
|---|---|
| MIT, MIT-0, MIT-CMU, Apache-2.0, BSD-2/3-Clause, ISC, 0BSD, PSF-2.0, Python-2.0, CNRI-Python, Zlib, Unlicense, CC0-1.0, BlueOak-1.0.0 | allowed as dependencies; code may be adapted with notices kept |
| MPL-2.0 | allowed **unmodified** as a dependency (file-level copyleft); reviewed per package |
| LGPL-2.1/3.0 | allowed only as an unmodified, separately loaded library; reviewed per package |
| OFL-1.1 | fonts only, bundled unmodified |
| CC-BY-4.0 | data only, with attribution |
| GPL, AGPL | not in the Apache core without the owner's approval; ideas only |
| SSPL, BSL, Elastic, other source-available | not allowed without review |
| No licence | never copy code |

A licence of a scraping library does not grant permission to scrape a site; site terms are reviewed separately
(`docs/architecture/INTEGRATION_CONTRACTS.md`).

## Reviewed exceptions (from `compliance/license-policy.json`)

| Package | Ecosystem | Licence | Why it is acceptable |
|---|---|---|---|
| certifi | Python | MPL-2.0 | unmodified library |
| tqdm | Python | MPL-2.0 AND MIT | unmodified, transitive |
| psycopg, psycopg-binary | Python | LGPL-3.0-only | unmodified library, optional PostgreSQL mode |
| pypdfium2 | Python | BSD-3-Clause / Apache-2.0 + bundled PDFium licences | unmodified wheel |
| @fontsource/noto-sans, -mono, -serif | npm | OFL-1.1 | font files bundled unmodified |
| @img/sharp-* (libvips builds) | npm | LGPL-3.0-or-later (with Apache-2.0/MIT parts) | unmodified, dynamically loaded binary used by Next.js image optimisation |
| caniuse-lite | npm | CC-BY-4.0 | build-time browser data, attributed |

## Other assets

| Asset | Licence / source | Notes |
|---|---|---|
| Resume Matcher code, PDF templates, `assets/*` screenshots and demo media | Apache-2.0, upstream | upstream branding media kept for attribution in `docs/UPSTREAM_README.md`; not used as CareerNexus branding |
| SkillBridge code, 3D-style SVG icons | Apache-2.0, original | |
| Docker base images | `node:24.22.1-bookworm`, `python:3.14-slim-bookworm` (Debian packages incl. Chromium, fonts-noto-cjk) | distro licences; image SBOM via `docker sbom`/Syft when a release is published |
| Skill taxonomy, sample datasets | original, synthetic | see `DATA_PROVENANCE.md` |
| Model weights | none bundled | remote providers or user-installed Ollama models; their licences are the user's choice |

## Tools evaluated

| Tool | Licence | Decision |
|---|---|---|
| own `scripts/check_licenses.py` (stdlib only) | Apache-2.0 | **used**: reads PEP 639 `License-Expression`, then classifiers; npm from `package-lock.json` |
| pip-licenses | MIT | not used: reported 52 of 109 packages as UNKNOWN (no PEP 639 support in the tested run) |
| cyclonedx-bom (`cyclonedx-py`) | Apache-2.0 | **used** in CI for the Python SBOM |
| `npm sbom` | built into npm | **used** in CI for the npm SBOM |
| pip-audit, `npm audit` | Apache-2.0 / npm | **used** in CI |
| OSV-Scanner, Syft, ORT | Apache-2.0 | deferred: overlap with the above; Syft is the candidate for image SBOMs at release time |
