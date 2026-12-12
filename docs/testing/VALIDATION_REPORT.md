# Validation report (Phase 2, 2026-12-11)

What was run on branch `claude/careernexus-v2-agentic-platform`, and what it showed. Nothing here is estimated.

## Local runs (Linux container, Python 3.14, Node 24.22.1)

| Check | Command | Result |
|---|---|---|
| Backend suite | `cd apps/backend && uv run pytest -q` | **2,094 passed, 2 failed, 7 skipped.** The 2 failures are `test_pdf_multilingual_flow.py` (A4 and Letter): this container's fonts turn some characters into private-use glyphs in extracted PDF text. Same 2 failures before any Phase 2 change; they pass in GitHub Actions |
| CareerNexus tests | `uv run pytest tests/unit/test_careernexus.py tests/integration/test_careernexus_api.py` | **33 passed** |
| Frontend after the Command Center | `npm run lint` · `npm run typecheck` · `npm test` · `npm run build` | pass; **1,687 tests** (7 new: API client contracts, empty states, approve sends the payload hash); `/agents` builds |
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

## Live job boards (2026-12-11, GitHub Actions "Job board live smoke", read-only)

| Board | Postings parsed | Result |
|---|---|---|
| `greenhouse:gitlab` | 232 | all parsed with full descriptions (up to ~7,000 characters) |
| `lever:palantir` | 309 | all parsed |
| `ashby:openai` | 903 | all parsed |

Every "flagged" posting in the first run was flagged only for being listed more than 60 days. A board API lists open
roles only, so that rule was wrong for board postings; age is now an "Info:" note and does not flag them. Postings were
not stored; the workflow prints counts and three titles per board.

## Agent Command Center in a browser (2026-12-11)

Backend and the production frontend build were started locally with the synthetic profile and one imported synthetic
posting. In headless Chromium, `/agents` loaded with no console errors and showed the waiting run, its eight tasks, the
match table, the event log and the approval card with the resume and its claim map. Clicking Approve resumed the run;
the application moved to APPROVED; entering a confirmation reference moved it to SUBMITTED. History:
DISCOVERED → SHORTLISTED → PREPARING → READY_FOR_REVIEW → APPROVED → SUBMITTED.

## AI rewording and cost tracking (2026-12-11, branch `claude/careernexus-ai-rewrite`)

| Check | Result |
|---|---|
| `tests/unit/test_careernexus_ai_rewrite.py` (fake model) | **10 passed**: a faithful rewording is applied; one that adds Kubernetes and changes 30% to 45% is rejected and the original stays; a tampered rewrite claim fails the validator; only bullets are sent (no name, email or role header); one call per run; daily cap, per-run cap and AI off each stop the call before it is made; a failed call keeps the deterministic draft and no key reaches the report; the workflow rewords only when the run asks and respects `max_llm_calls: 0` |
| `tests/integration/test_careernexus_ai_contract.py` | **1 passed**: through the real LiteLLM path to a respx-mocked Groq endpoint; request has the model, JSON mode and bearer key; recorded tokens 700/300 and cost equal LiteLLM's price for `groq/openai/gpt-oss-20b` |
| CareerNexus suites together | **44 passed** |
| Backend suite | **2,104 passed, 7 skipped, 3 failed**: the 2 known container-font PDF tests, and `test_ai_operation_budgets.py::test_deadline_during_claim_retires_committed_owner_before_returning`, a timing test of the upstream AI budget that failed once while the frontend build ran at the same time; it passes alone (59/59), with and without this change |
| Frontend | lint, typecheck and Swiss guard clean; **1,689 tests** passed (2 new); `npm run build` passes |
| Browser | Backend + production frontend with a local OpenAI-compatible stub model. Ticking "Reword my bullets with AI" sent `ai_rewrite: true`; the resume review showed "AI reworded 1 of 7 bullets · 1 rejected by the checks · price unknown (850 tokens)", the before/after text and the rejection reasons; the status strip showed "AI spend (30 days): $0.0000 · 1 call (1 unpriced)". No console errors |

Not run: a call to a real paid provider (no key in this environment, and provider hosts are blocked by its proxy).

## One application store, step 1 (2026-12-11, branch `claude/careernexus-one-application-store`)

| Check | Result |
|---|---|
| `tests/unit/test_careernexus_one_store.py` | **6 passed**. Tracker and run records show in one list. Picking "saved" again does not pull a run's READY_FOR_REVIEW record back. Tracker "applied" is stored as SUBMITTED with `self_reported` evidence. A person can't set APPROVED, and can't set SUBMITTED without a reference unless one was given before; corrections and HIRED work. The old `applications.json` is imported once (ids, history, notes, fit, deadline kept; a broken record skipped; file renamed `.migrated`); a demo reset removes only demo records; an older database file gets the new columns |
| Existing SkillBridge tracker tests (`tests/unit/test_skillbridge.py`) | pass unchanged on the new store |
| Backend suite | **2,111 passed, 7 skipped, 2 failed** (the 2 known container-font PDF tests) |
| Frontend | lint, typecheck and Swiss guard clean; **1,690 tests** passed (1 new); `npm run build` passes |
| Browser | Backend started with a synthetic old `applications.json` (2 records): it was imported at startup and renamed. A run on an imported posting reached READY_FOR_REVIEW. The SkillBridge Applications page showed all 3 (the run's card says "From an agent run · ready for review"); setting Example Cloud to "applied" there showed on `/agents` as "submitted" with "imported from the old tracker · submission self-reported". No console errors |

## One view of all applications (2026-12-11, branch `claude/careernexus-one-application-view`)

| Check | Result |
|---|---|
| `tests/integration/test_careernexus_api.py::test_board_cards_list_the_kanban_read_only` | passes: cards newest first, only the listed fields (no notes or resume ids), and reading creates no pipeline record and moves no card |
| `tests/tracker-pipeline-records.test.tsx` (new, 3 tests) | the band stays hidden when the pipeline is empty or can't be read; it lists records read-only with translated statuses, marks a job also on the board, and links to `/agents`; `sameJobKey` folds case and spaces |
| `tests/command-center.test.tsx` (1 new) | `/agents` lists Kanban cards, marks the job in both lists, and does not label a Kanban "applied" card as a submission |
| Backend suite | **2,112 passed, 7 skipped, 2 failed** (the 2 known container-font PDF tests) |
| Frontend | lint, typecheck and Swiss guard clean; **1,694 tests** passed; locale parity holds for the 7 locale files; `npm run build` passes |
| Browser | Two synthetic Kanban cards added through `POST /api/v1/applications`. `/agents` showed "On the Kanban board (2)" with "also in the pipeline" on Example Robotics, and the pipeline record "also on the Kanban board". `/tracker` showed the Pipeline band with 3 records and its 7 columns unchanged. No console errors |

## Not verified
- The scheduler inside a long-running API process (unit tests cover the lease and firing, not hours of uptime).
- Windows. Everything is standard-library paths and SQLite, but nothing was run on Windows here.
