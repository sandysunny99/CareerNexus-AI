# Progress

## 2026-11-10: MVP (simplified build)

**Base:** srbhr/Resume-Matcher @ `950b700b3cc84ba8543e954d4212d7c375b09a27` (Apache-2.0), cloned into this folder.
Committed to a local git repo on branch `main`. No remote push, no deploy.

### Built
| Spec section | What exists now | Where |
|---|---|---|
| 5.2 taxonomy + extraction | 66-skill curated taxonomy (aliases, clusters, related, prerequisites, hours, docs links); whole-term alias matching; evidence context (skills list / experience / projects); months used; recency `0.5^(m/36)`; proficiency 0–4 | `apps/backend/app/skillbridge/taxonomy.py`, `resume_profile.py`, `data/taxonomy.json` |
| 5.1 ingestion (part) | Section split by heading lexicon, date ranges with overlap merging, degree level, PII redaction for blind mode, PDF/DOCX via the base parser | `resume_profile.py`, router `/extract-text` |
| 5.3 JD analyser | Required/preferred via cues + headers, position/repetition weights, min years + degree constraints with severity, seniority, JD quality check, SHA-256 cache | `jd_analyzer.py` |
| 5.4 ATS score v2 | Gate (pass/fail/unknown with detail), 8 deterministic components, JD-adaptive weights with None re-normalisation, fusion hooks for semantic + LLM rubric (λ = 0.25), explanation, red flags (injection, stuffing, uncorroborated skills, overlapping roles) | `scoring.py` |
| 5.5 gaps | Gap list, priority, Kahn topological learning path + weekly packing, uplift simulator, radar data, gap interview questions | `gap.py` |
| 5.7 recruiter (part) | Rank up to 25 resumes (gate, then score), blind mode, near-duplicate flag (Jaccard ≥ 0.9), pool analytics, CSV export, batch upload | `recruiter.py`, `routers/skillbridge.py` |
| Feature 6 | One resume vs many JDs | `POST /skillbridge/match-jobs` |
| UI | `/skillbridge` page: candidate score card + recruiter table (Swiss style, guard clean) | `apps/frontend/app/(default)/skillbridge/page.tsx` |

### Tests
- New: `tests/unit/test_skillbridge.py`, **14 passed**. Covers dates, the JD analyser and cache, profile evidence, strong vs weak ranking, the gate,
  weight re-normalisation, prompt-injection resistance (≤ 2 points), name-swap fairness (< 1 point), stuffing flag,
  gaps, learning path, uplift, PII redaction, recruiter ranking/dedup/CSV, and the API endpoints.
- Upstream baseline on this Windows machine: **1,997 passed, 18 skipped, 9 failed, 7 errors**. The failures are Windows-specific upstream tests
  (POSIX file permissions in `test_crypto`, `test_monitor_servers`/`test_e2e_monitor_collect`, the Ollama transport contract,
  and a SQLite error in `test_temperature_request_contract`). None of them touch SkillBridge code. They are expected to pass on Linux/CI.
- Frontend: `tsc --noEmit` clean, oxlint clean, Swiss guard 0 hits, `swiss-guard.test.ts` passing.
- Manual: ran both servers, scored a resume and ranked 2 candidates at http://localhost:3000/skillbridge. No console errors.

### Deferred (needs the owner, or a later phase)
- [ASK] LLM + embedding keys → turn on `S_sem` (embeddings) and the verified-quote LLM rubric (top-K, 3 samples).
- [ASK] O\*NET / ESCO taxonomy import, after their licences are checked.
- Phase 1 hosted mode: accounts/roles, Postgres + pgvector, audit log, rate limits.
- ML modules (role classifier, learning-to-rank, calibration, Isolation Forest), the `eval/` gold set and `make eval`.
- UI redesign (two style directions), charts (radar, gauge), kanban/compare, RAG chat over the pool.
- [ASK] Render deployment: free demo vs `1c-2g` plan.

### Next step
Once the LLM/embedding keys are in `.env`, add an embeddings path next to `app/llm.py` and pass `semantic_score` into `score_resume`.

## 2026-11-10 update: datasets, features, new UI, env file

### Added
- **Datasets.** Built-in synthetic samples (6 JDs, 10 resumes including an adversarial one, 13 graded labels). A custom
  dataset folder (`apps/backend/data/skillbridge/` or `SKILLBRIDGE_DATA_DIR`) holds JDs, resumes, labels and a custom
  taxonomy. Every change clears the caches, so the taxonomy, gap demand, adjacent skills, job fit and evaluation adapt at once.
  It's managed from the Datasets tab or the `/datasets/custom/*` endpoints.
- **Features.** Adjacent skills (association rules over the JD corpus), bullet rewrites with `[X%]` placeholders, job fit
  across all dataset JDs, a ranking evaluation (NDCG@5, MRR, Precision@3, adversarial flag rate; CLI:
  `uv run python -m app.skillbridge.evaluate`), sample loaders, recruiter score histogram, and study hours per week.
- **UI.** A new landing page at `/` (hero with a live score card, 3D-style icon feature tiles, how-it-works, CTA, footer).
  The `/skillbridge` workspace has four tabs: Candidate, Job fit, Recruiter and Datasets. It adds a gauge, a stacked contribution bar
  and a radar chart, plus light ("paper") and dark ("command centre") themes. Checked at 390 px width with no horizontal scroll.
- **Env.** `.env.example` lists every key with an empty value and notes, and a git-ignored copy is at `apps/backend/.env`.
  Keys whose empty value would crash startup are kept commented.
- **Fix.** The JD analyser read short requirement lines such as "- Must have Apex and SOQL" as section headers and
  dropped their skills. Lines that name skills are now never headers.

### Metrics on the sample datasets
NDCG@5 0.98 · MRR 1.0 · Precision@3 0.61 · adversarial resumes flagged 1/1 (6 JDs × 10 resumes).

### Tests
- SkillBridge: **22 passed** (adds datasets, custom taxonomy adaptation, demand/adjacent skills, name validation,
  evaluation, bullet rewrites, dataset endpoints).
- Frontend: tsc clean, oxlint clean, vitest 1,679/1,680. The one failure, `builder-community-links`, was a timeout under
  full-suite load and passes when run alone.
- Full backend suite with the new `apps/backend/.env` in place: **2,019 passed**, with the same 9 failed and 7 errors as the
  untouched Windows baseline (1,997 + 22 new). No regressions.
- Manual browser check: landing (dark and light), candidate scoring from samples, recruiter ranking of the dataset pool,
  Datasets tab with evaluation, 390 px mobile layout. No new console errors.

### Next step
Fill `LLM_*` / `EMBEDDING_*` in `apps/backend/.env` to start the semantic score and LLM rubric, or add your own JDs and
labels in the Datasets tab and watch the evaluation metrics change.

## 2026-11-10 update: one app with profile memory, fit check, applications, upskill

Merged ideas from volcengine/OpenViking, AienTech/dossier (both AGPL-3.0, ideas only) and ai-job-search-dev/ai-job-search
(MIT). The analysis is in `docs/DECISIONS.md`; the new structure is in `docs/ARCHITECTURE.md`.

- **Profile memory** (`profile_memory.py`): sb:// tree with L0/L1/L2 layers, scoped search, resume import (one entry per
  role or project), preferences, outcome memories, export/import/delete everything, and a strength meter.
- **Fit check** (`fit.py`): eligibility, language, location and deal-breaker gates, then technical / experience /
  work-style / career dimensions (30/25/15/30), a verdict and a recommendation.
- **Applications** (`applications.py`): tracker with status history, dedup key, fit snapshot, funnel, response rate,
  follow-ups after 10 quiet days, deadlines, outcome → memory, and a calibration note.
- **Upskill**: a gap heatmap across active applications (optionally the datasets) with a weekly plan.
- **UI**: the workspace now has a sidebar in four groups (My job search · ATS scoring · Hiring · Data). There are new Profile,
  Fit check, Applications and Upskill screens, and "Use my profile" in Score a resume.
- **Datasets**: a 7th sample JD (Berlin, needs fluent German and EU work rights, on-site) that exercises the gates. Also a demo
  profile (`profile_demo.json`) with three applications and two new labels.
- **Tests**: SkillBridge **32 passed** (memory layers/search/URI safety, resume import + export round trip, preferences
  validation, all gates, applications lifecycle + memory + dashboard, dedup key, demo + upskill, endpoints).
  Frontend tsc and oxlint are clean. A browser check of Profile, Fit check, Applications and Upskill ran against a scratch data folder,
  so nothing was written to your real data.

## 2026-11-10 update: LLM keys and AI layer

- Keys moved to the git-ignored `apps/backend/.env`. Local history was cleaned of the keys and nothing had been pushed.
- `app/skillbridge/ai.py`: provider auto-detection, semantic score (MaxSim + calibration), evidence-quoting rubric
  (redaction, delimiters, quote verification, 3-sample median, λ = 0.25), and a smoke test (`/ai/smoke`,
  `python -m app.skillbridge.ai`). The smoke test gave Groq chat ok in ~1.1 s and NVIDIA embedding ok in ~0.7 s (2048 dimensions).
- Live check: a strong resume scored 86.4 → 88.5 with AI (rubric 100, every quote verified). A weak resume with injection
  text scored 21.8 → 18.4: the injection was ignored and no quote verified. The stuffed resume scored 31.6 → 26.2.
- **Tests**: SkillBridge **38 passed** (adds config/key hiding, quote verification, rubric aggregation, a mocked rubric with
  injection, mocked semantic scoring, and report fusion). All offline.

## 2026-12-11: CareerNexus Phase 2 (branch `claude/careernexus-v2-agentic-platform`)

- **Milestone 0.** Docker build fixed (litellm/filelock conflict at `pip check`); filelock and dompurify advisories
  patched; CI added for pull requests; Actions pinned; licence check, SBOMs and secret scan; NOTICE and compliance docs;
  packages renamed `careernexus-backend` / `careernexus-ui` with the old CLI names kept.
- **NexusFlow slice.** `discover_and_prepare` workflow: profile → Greenhouse/Lever/Ashby discovery → verification and
  dedup → SkillBridge match with eligibility → selection → evidence-backed resume → validation → approval. API under
  `/api/v1`. Tests: `tests/unit/test_careernexus.py`, `tests/integration/test_careernexus_api.py`.
- Details: [docs/architecture/NEXUSFLOW.md](architecture/NEXUSFLOW.md),
  [docs/testing/VALIDATION_REPORT.md](testing/VALIDATION_REPORT.md).

## 2026-12-11: Agent Command Center and live board check (branch `claude/careernexus-command-center`)

- `/agents` page: runs, tasks, SSE events, approval inbox with the resume and claim map, watchlist, applications.
- Live read-only check of the adapters on three real boards; board postings are no longer flagged for age alone.
- A new run skips jobs whose application is already in review or later, and records never move backwards.

## 2026-12-11: AI bullet rewording and model cost tracking (branch `claude/careernexus-ai-rewrite`)

- Optional per-run AI rewording of experience bullets; each reworded bullet must keep its facts, and the validator checks it again.
- One model call per run, per-run and daily cost caps, tokens and cost stored per call and shown in the Command Center.
- Tests: unit tests with a fake model, a LiteLLM contract test over respx, and a browser check against a local stub model.

## 2026-12-11: one application store, step 1 (branch `claude/careernexus-one-application-store`)

- The SkillBridge tracker reads and writes `cn_applications`, the same table as NexusFlow; both screens show one list.
- The old `applications.json` is imported once at startup and renamed `.migrated`.
- Person-made status changes follow `USER_SETTABLE`; tracker "applied" is stored as self-reported. New `HIRED` status.
- Next: the upstream Kanban board moves onto the same store (replaced by the one-view step below).

## 2026-12-11: one view of all applications (branch `claude/careernexus-one-application-view`)

- The Kanban keeps its own table (owner's choice, DECISIONS #33). `/agents` lists its cards read-only, and `/tracker`
  has a Pipeline band listing the shared-store records, with a link to `/agents`.
- A job in both lists is marked on each side. A Kanban "applied" column is not counted as a submission.
