# Implementation status

Checked 2026-12-11. Labels:
**Verified** = implemented and a test or run in this audit exercised it ·
**Implemented, not verified** = code exists, nothing here ran it end to end ·
**Partial** · **Config only** · **Planned** · **Broken** · **Duplicated** · **Obsolete** · **Missing**.

## Resume intelligence (from Resume Matcher + SkillBridge)

| Component | Status | Evidence |
|---|---|---|
| Deterministic ATS score v2 (gate, 8 components, explanation) | Verified | `tests/unit/test_skillbridge.py` (39 pass); evaluation run |
| JD analyser (required/preferred, constraints, seniority) | Verified | same suite |
| Skill taxonomy + alias matching | Verified | same suite; taxonomy is small and curated (no O*NET/ESCO) |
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
| SkillBridge application tracker (JSON) | Verified · Duplicated | unit tests; overlaps upstream SQLite Kanban tracker |
| Upstream Kanban tracker (SQLite, `/applications`) | Verified · Duplicated | upstream tests |
| Follow-up reminders | Partial | computed on read; nothing schedules or notifies |
| Outcome calibration | Partial | stores outcomes and shows a comparison; no model is fitted |
| Unified career database | Missing | three stores today: SQLite (upstream), JSON (SkillBridge), Google Sheet (n8n) |

## Job search automation

| Component | Status | Evidence |
|---|---|---|
| n8n workflow (Adzuna → Claude score → tailor → message → Sheet; follow-ups; weekly lesson) | Config only · Obsolete as a runtime | credentials empty, placeholders, `active: false`; moved to `workflows/legacy/` |
| In-app job discovery | Missing | no adapter for any job source |
| Job verification, dedup across sources, freshness | Missing | n8n only dedups by title+company inside one batch |
| Scheduling | Missing | n8n schedule trigger only |
| Supervisor / agents / approvals / audit log | Missing | no code |
| Gmail / Calendar | Missing | |
| Company research, interview lab (beyond gap questions) | Partial | gap-based interview questions exist; no research agent |

## Platform

| Component | Status | Evidence |
|---|---|---|
| FastAPI backend, loopback-only by default | Verified | `config.py` host `127.0.0.1`; host guard tests |
| Next.js frontend | Verified | tsc clean, 1,680 vitest pass |
| LLM provider layer (LiteLLM, many providers, keys encrypted at rest) | Verified (mocked) | upstream tests |
| MCP server + `resume-matcher` CLI | Implemented, not verified | upstream tests only |
| Docker image | Implemented, not verified · Broken publish | `docker-publish.yml` failed on push (ISSUE-01); not built here |
| Postgres mode | Config only | `docker-compose.postgres.yml`; not run |
| Pre-push hook | Config only | needs `git config core.hooksPath .githooks` |
| CI for PRs | Missing | upstream deliberately has none |
| Dependency hygiene | Broken | `filelock` and `dompurify` advisories (ISSUE-03/04) |
