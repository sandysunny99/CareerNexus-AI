# Implementation gap analysis (Phase 2, 2026-12-11)

What the Phase 2 brief asked for, what the repository had before this branch, and what exists now.
Labels: **Verified** (a test or run on this branch exercised it), **Unverified** (code exists, not exercised end to end),
**Partial**, **Planned**, **Blocked**.

## Milestone 0: build, CI and compliance

| Item | Before | Now | Status |
|---|---|---|---|
| Docker build | Failed at `pip check` (litellm 1.108.0 needs `filelock<4`; lock had 4.2.1) | litellm 1.109.1, filelock 4.3.3; hashes and `pip check` kept | Verified locally (`pip install --require-hashes` + `pip check`) and in CI (Docker build job) |
| Node and Python versions | Node 22 in docs vs 24 in `.nvmrc` | Node 24.22.1 everywhere; Python 3.14 | Verified |
| Deprecated Actions | Tag-pinned, older majors | Current majors, SHA-pinned, node24 runtimes | Verified (CI ran) |
| CI separated from publishing | Publish on every push (fixed in PR #1) | `ci.yml` on PRs and pushes; publish manual only | Verified |
| CI checks | none | backend lint/format/tests/lock/pip check/pip-audit/licences/SBOM; frontend lint/types/tests/build/audit/licences/SBOM; secret scan; Docker build | Verified (CI ran on PR #2) |
| Rebrand | upstream names | `careernexus-backend`, `careernexus-ui`, `careernexus`/`careernexus-mcp` CLIs (old names kept), image name | Verified (tests pass) |
| NOTICE, notices, licence matrix, provenance, code register, SBOM | partial notices | all present; SBOMs built in CI as artifacts | Verified |

## Milestones 1 to 3: first vertical slice

| Step from the brief | Where | Status |
|---|---|---|
| 1. Start a user-requested workflow | `POST /api/v1/agents/runs` | Verified (API test) |
| 2. Load the approved profile | `profile.py` (SkillBridge memory, versioned, frozen as evidence) | Verified |
| 3. Retrieve permitted listings | `job_sources.py`: Greenhouse, Lever, Ashby; watchlist; manual import | Verified against recorded-shape fixtures. **Live boards: Unverified** (this environment's network blocks them) |
| 4. Verify and de-duplicate | `jobs.py`: source id + canonical URL; similarity only flags | Verified |
| 5. Match with eligible / ineligible / unknown | `matching.py` on SkillBridge fit | Verified |
| 6. Select an opportunity | `select_opportunity` task | Verified |
| 7. Evidence-backed resume, claim map, no placeholders | `resume_prep.py` | Verified (core mode: selection, not rewriting) |
| 8. Validate | `validate_resume` | Verified, including negative cases |
| 9. Persist full workflow state | `cn_agent_runs.state`, tasks, events, checkpoints | Verified |
| 10. Expose through API or frontend | API | Verified (API). Frontend: **Planned** |

## Supervisor requirements

| Requirement | Status |
|---|---|
| Typed state with all 18 fields | Verified |
| Task states and transitions | Verified |
| Timeout, retries with backoff, idempotency key, structured result per task | Verified |
| Persistent checkpoints; restart continues | Verified (simulated crash with a stale lease) |
| No repeat of an approved action after restart | Verified for the ledger; no external action exists yet to use it |
| Uncertain external result is unknown | Verified (ledger) |
| APScheduler stable line, single instance | Verified (3.11.3; lease tests). Long-running scheduler process: Unverified |
| Core / AI-enhanced / connected modes | Partial: modes reported; AI-enhanced adds only the existing SkillBridge scores |
| Application statuses and evidence rule | Verified |
| Approvals bound to job, employer, destination, resume version, answers, attachments, action, expiry, payload hash | Verified |

## Still open

| Gap | Plan |
|---|---|
| Agent Command Center UI (runs, events, approvals, resume diff) | Next milestone; API is ready |
| LangGraph | Deferred (DECISIONS #23); revisit after the cooldown clears its JSON-library fix |
| AI resume rewriting and model cost tracking | Next; must pass the existing validator and the per-run budget |
| Adzuna and other aggregators | Planned; needs the user's API key and terms review |
| Gmail / Calendar, company research, interview lab | Planned (Milestones E to G) |
| One application store instead of three | ISSUE-17 |
| Live smoke test against real boards | Blocked here (network allowlist); run `POST /api/v1/career/jobs/search` locally |
