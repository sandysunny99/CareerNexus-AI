# Implementation status

Checked 2026-12-11; Phase 2 rows updated the same day on branch `claude/careernexus-v2-agentic-platform`. Labels:
**Verified** = implemented and a test or run in this audit exercised it ·
**Implemented, not verified** = code exists, nothing here ran it end to end ·
**Partial** · **Config only** · **Planned** · **Broken** · **Duplicated** · **Obsolete** · **Missing**.

## Resume intelligence (from Resume Matcher + SkillBridge)

| Component | Status | Evidence |
|---|---|---|
| Deterministic ATS score v2 (gate, 8 components, explanation) | Verified | `tests/unit/test_skillbridge.py` (39 pass); evaluation run |
| JD analyser (required/preferred, constraints, seniority) | Verified | same suite |
| Skill taxonomy + alias matching | Verified | On 17 Dec 2026, 39 SkillBridge tests and 2 related skill tests passed locally. The curated taxonomy indexes links in both directions and resolves ties by evidence, then name. |
| Skill-gap, learning path, uplift, adjacent skills | Verified | same suite |
| Red flags (prompt injection, stuffing, uncorroborated skills) | Verified | same suite; pattern-based only |
| Recruiter ranking, blind mode, dedup, CSV | Verified | same suite |
| Ranking evaluation (NDCG@5, MRR, P@3) | Verified | `python -m app.skillbridge.evaluate` → 0.983 / 0.857 / 0.619 on **synthetic** data |
| Semantic score (embeddings) | Implemented, not verified | `ai.py`; needs `NVIDIA_API_KEY` or Cloudflare; mocked tests only here |
| Evidence-quoting LLM rubric | Implemented, not verified | `ai.py`; needs Groq key; mocked tests only here |
| Resume tailoring, cover letter, outreach (upstream LLM) | Implemented, not verified | upstream tests pass with mocked LLM; no provider called |
| PDF export (headless Chromium) | Implemented, not verified | most PDF tests pass; 2 multilingual text-extraction tests fail and 7 skip in this container (fonts/Chromium), see REPOSITORY_AUDIT §4 |
| Resume parsing (PDF/DOCX via markitdown) | Verified | upstream integration tests |
| ATS parse round-trip check (upstream) | Verified | upstream tests |
| Upstream v1 ATS score (`routers/ats.py`) | Duplicated | v1 and SkillBridge v2 run side by side (DECISIONS #5) |

## Profile, memory, tracking

| Component | Status | Evidence |
|---|---|---|
| Profile memory (`sb://` tree, L0/L1/L2, BM25 find) | Verified | unit tests; JSON files, single user |
| Fit check (gates + 4 dimensions) | Verified | unit tests |
| SkillBridge application tracker | Verified | shares `cn_applications` with NexusFlow; one-time import of the old `applications.json`; unit tests. The upstream Kanban keeps its own table by the owner's choice (DECISIONS #33) |
| Upstream Kanban tracker (SQLite, `/applications`) | Verified | upstream tests; its cards are listed read-only on `/agents` (`GET /api/v1/career/board-cards`), and `/tracker` lists the pipeline records in a read-only band; integration and vitest tests, browser check |
| Follow-up reminders | Partial | computed on read; nothing schedules or notifies |
| Outcome calibration | Partial | stores outcomes and shows a comparison; no model is fitted |
| Unified career database | Partial | NexusFlow's `careernexus.db` holds runs, jobs, matches, resume versions, approvals and pipeline applications; upstream SQLite and SkillBridge JSON remain |

## Job search automation

| Component | Status | Evidence |
|---|---|---|
| n8n workflow (Adzuna → Claude score → tailor → message → Sheet; follow-ups; weekly lesson) | Config only · Obsolete as a runtime | credentials empty, placeholders, `active: false`; moved to `workflows/legacy/` |
| In-app job discovery (Greenhouse, Lever, Ashby, manual import) | Verified | fixtures in `tests/unit/test_careernexus.py`; live read-only check on three real boards (VALIDATION_REPORT) |
| Job verification, dedup across sources, freshness | Verified | source id + canonical URL; similarity flags only; scam and freshness rules |
| Scheduling | Verified (unit) | APScheduler 3.11.3, opt-in, lease; a long-running process was not exercised |
| NexusFlow supervisor, approvals, event log | Verified | checkpoints, retries, timeouts, lease, cancel/resume, payload-bound approvals; API tests |
| Offer evaluation (decision band, posting legitimacy, evidence confidence, integrity guard) | Verified (unit) | `tests/unit/test_careernexus_evaluation.py`, incl. a run where an injected posting is held for research; Command Center vitest. Not yet run against live boards |
| Evidence-backed resume + validator | Verified | claim map; negative tests for invented numbers, skills, lines and placeholders |
| Agent Command Center UI (`/agents`) | Verified | vitest; driven in a browser against a running backend (VALIDATION_REPORT) |
| AI bullet rewording + model cost tracking | Verified (mocked provider) | per-bullet fact checks, validator re-check, one call per run, per-run and daily caps; unit tests, LiteLLM contract test over respx, browser check against a local stub model. Not yet run against a paid provider |
| Gmail / Calendar | Missing | |
| Company research, interview lab (beyond gap questions) | Partial | gap-based interview questions exist; no research agent |

## Platform

| Component | Status | Evidence |
|---|---|---|
| FastAPI backend, loopback-only by default | Verified | `config.py` host `127.0.0.1`; host guard tests |
| Next.js frontend | Verified | tsc clean, 1,680 vitest pass |
| LLM provider layer (LiteLLM, many providers, keys encrypted at rest) | Verified (mocked) | upstream tests |
| MCP server + `resume-matcher` CLI | Implemented, not verified | upstream tests only |
| Docker image | Verified (build) | CI Docker job builds it; publishing is manual |
| Postgres mode | Config only | `docker-compose.postgres.yml`; not run |
| Pre-push hook | Config only | needs `git config core.hooksPath .githooks` |
| CI for PRs | Verified | `.github/workflows/ci.yml` |
| Dependency hygiene | Verified | pip-audit and npm audit clean; licence allowlist; SBOMs |
