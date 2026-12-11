# Validation report (Phase 2, 2026-12-11)

What was run on branch `claude/careernexus-v2-agentic-platform`, and what it showed. Nothing here is estimated.

## Local runs (Linux container, Python 3.14, Node 24.22.1)

| Check | Command | Result |
|---|---|---|
| Backend suite | `cd apps/backend && uv run pytest -q` | **2,094 passed, 2 failed, 7 skipped.** The 2 failures are `test_pdf_multilingual_flow.py` (A4 and Letter): this container's fonts turn some characters into private-use glyphs in extracted PDF text. Same 2 failures before any Phase 2 change; they pass in GitHub Actions |
| CareerNexus tests | `uv run pytest tests/unit/test_careernexus.py tests/integration/test_careernexus_api.py` | **33 passed** |
| Lint and format | `uv run ruff check .` · `uv run ruff format --check .` | clean |
| Hash-locked install | `pip install --require-hashes --no-deps -r requirements-lock.txt` then `pip check` | installs; "No broken requirements found" (the old lock failed here) |
| Python advisories | `uvx pip-audit==2.10.1 -r requirements-lock.txt --require-hashes --disable-pip` | no known vulnerabilities |
| npm advisories | `npm audit --audit-level=high` | 0 vulnerabilities |
| Frontend | `npm ci` · `npm run lint` · `npm run typecheck` · `npm test` · `npm run build` | all pass (build: 14 routes) |
| Licences | `python scripts/check_licenses.py python` / `npm package-lock.json` | 108 Python and 161 npm packages, 0 outside the policy |
| Secret scan | `git ls-files -z \| xargs -0 uvx --from detect-secrets==1.5.0 detect-secrets-hook --baseline .secrets.baseline ...` | passes; fails as expected on an injected fake key |
| SBOM | `cyclonedx-py requirements` · `npm sbom --sbom-format cyclonedx` | 110 Python and 83 npm components |

## GitHub Actions (PR #2)

The first CI run (commit `67be482`) passed the backend job (including the two PDF tests), the frontend job and the
Docker build. The secret scan failed on its own workflow file (the word "secrets" in `--baseline .secrets.baseline`);
that line is now in the reviewed baseline. Later runs are listed on the PR.

## What the tests prove

- **Adapters:** the Greenhouse, Lever and Ashby response shapes parse into full plain-text descriptions; unlisted Ashby
  jobs are dropped; bad board names and unknown providers are refused.
- **Verification and dedup:** scam postings and plain-http links are rejected; stale postings are flagged; the same job
  under a tracking URL or a re-fetch is recognised by canonical URL or source id; near-identical text is stored and only
  flagged.
- **Matching:** eligibility is three-way; a "must be a citizen" posting is ineligible for the synthetic profile.
- **Resume:** every line cites a profile line; the validator fails on an invented number, an unmapped line, a skill not in
  the profile, a placeholder and foreign evidence ids.
- **Engine:** retries with backoff, final failure, timeout, crash recovery from the last checkpoint with a stale lease, a
  second worker locked out, cancel, blocked tasks not retried, resume after failure without re-running completed tasks.
- **Approvals and ledger:** wrong hash refused, changed payload refused, single use, expiry; a STARTED tool call found after
  a crash becomes UNKNOWN and is not repeated; a connection error is UNKNOWN, not FAILED.
- **Slice:** synthetic profile + three synthetic boards → one request per board → scam rejected → ineligible job skipped →
  Python backend job selected → valid evidence-backed resume → approval → resumed run completes without fetching again →
  application APPROVED → SUBMITTED only with a confirmation reference. Also through the HTTP API, with SSE replay.

## Not verified

- **Live job boards.** This environment's network does not allow `boards-api.greenhouse.io`, `api.lever.co` or
  `api.ashbyhq.com` (proxy 403). The adapters were built from the public API documentation and tested on synthetic
  fixtures in those shapes. To check them, run the manual "Job board live smoke" workflow or, locally,
  `uv run python -m app.careernexus.smoke greenhouse:<board> lever:<site> ashby:<board>`.
- The scheduler inside a long-running API process (unit tests cover the lease and firing, not hours of uptime).
- Windows. Everything is standard-library paths and SQLite, but nothing was run on Windows here.
