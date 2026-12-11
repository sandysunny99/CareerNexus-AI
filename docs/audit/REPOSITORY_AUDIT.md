# Repository audit

Audit date: 2026-12-11. Auditor: Claude Code (cloud session), on the owner's request.
Scope: the public repository `sandysunny99/CareerNexus-AI`, compared with the owner's private SkillBridge repository.
Everything below was checked by reading files or running commands in a Linux container. Nothing was deployed, no
external account was configured and no job application was sent.

## 1. Git state

| Item | Finding |
|---|---|
| Remote | `origin` → `github.com/sandysunny99/CareerNexus-AI` (public, Apache-2.0 detected by GitHub) |
| Branches | `main` only (before this audit) |
| Commits | 1: `0a67108` "Initial import: SkillBridge ATS and n8n job-search agent workflow" (2026-12-11) |
| Tags | none |
| Open PRs | none |
| GitHub Actions | 1 run, **failed**: "Publish Docker Image" on the push to `main` (step *Build and push*). See ISSUE-01. |
| Unpushed local work | None found. The owner's local "AI RESUME" folder no longer exists (project notes, 2026-12-11). |

### Comparison with the private SkillBridge repository

the private SkillBridge repo is a fork of `srbhr/Resume-Matcher` at `950b700b` plus five SkillBridge commits (`e19d15b` → `cf12f1b`).
A file-by-file `diff -rq` of its `HEAD` against CareerNexus `main` shows the trees are the same except:

| Path | Difference |
|---|---|
| `README.md` | CareerNexus adds an intro on top of the SkillBridge README |
| `.gitignore` | CareerNexus adds patterns for keys and personal files (`*.key`, `credentials*.json`, `my resumes/`, ...) |
| `apps/backend/.env.sample`, `apps/frontend/.env.sample` | only in the private SkillBridge repo (upstream samples, empty). Not needed: `.env.example` covers them |
| `workflows/` | only in CareerNexus |

So **no SkillBridge functionality is missing** from CareerNexus. What is lost is history: CareerNexus is one squashed
commit, so upstream authorship and the SkillBridge commit trail are not in this repository. Attribution is kept in
`LICENSE`, `THIRD_PARTY_NOTICES.md` and `docs/UPSTREAM_README.md`.

Upstream drift: `srbhr/Resume-Matcher` has **248 commits** after `950b700b` (HEAD `0398de18`, 2026-12-11), many of them
tailoring, upload and LLM fixes. See ISSUE-08.

## 2. What the repository contains

| Area | Size | Notes |
|---|---|---|
| `apps/backend/app` | 141 files | FastAPI. Upstream Resume Matcher routers (`resumes`, `jobs`, `applications`, `config`, `enrichment`, `writing`, `resume_wizard`, `chatgpt`, `ats`, `health`) plus `skillbridge` (36 endpoints) |
| `apps/backend/app/skillbridge` | 13 modules, ~4.2k lines | the SkillBridge engine (see §3) |
| `apps/backend/tests` | 153 files | unit, service, integration, evals (evals off by default) |
| `apps/backend/e2e_monitor` | 22 files | upstream agentic end-to-end monitor (optional) |
| `apps/frontend` | Next.js 16 / React 19 / Tailwind v4 | 13 pages: upstream `/dashboard`, `/builder`, `/tailor`, `/tracker`, `/queue`, `/resume-wizard`, `/settings`, `/classic`, print routes; SkillBridge `/` and `/skillbridge` |
| `apps/frontend/tests` | 167 files | vitest + Testing Library |
| `workflows/` | 1 n8n JSON | moved to `workflows/legacy/` in this branch |
| `docs/` | `ARCHITECTURE`, `BUILD_SPEC`, `DECISIONS`, `PROGRESS`, `UPSTREAM_README` | SkillBridge-era docs, still accurate for SkillBridge |
| Infra | `Dockerfile`, `docker-compose.yml`, `docker-compose.postgres.yml`, `docker/start.sh`, `.github/workflows/docker-publish.yml`, `.githooks/pre-push` | all inherited from upstream |
| Agent files | `CLAUDE.md` (`@AGENTS.md`), `AGENTS.md`, `.claude/CLAUDE.md`, `.claude/settings.json`, `.claude/skills/resume-matcher/SKILL.md` | upstream; `.claude/CLAUDE.md` links to `docs/agent/` and `docs/portable/`, which are git-ignored and absent (ISSUE-10) |
| Lockfiles | `apps/backend/requirements-lock.txt` (hash-pinned), `apps/frontend/package-lock.json` | `uv.lock` is git-ignored by the inherited `.gitignore` |

## 3. SkillBridge engine (the part worth building on)

| Module | Does | Storage |
|---|---|---|
| `jd_analyzer.py` | required/preferred split, weights, min-years and degree constraints, seniority, JD quality, SHA-256 cache | memory |
| `resume_profile.py` | sections, date ranges with overlap merge, skill evidence, recency, proficiency 0–4, PII redaction | — |
| `taxonomy.py` + `data/taxonomy.json` | curated skill list with aliases, clusters, prerequisites | file |
| `scoring.py` | ATS score v2: gate → 8 deterministic components → JD-adaptive weights → explanation; red flags (injection, stuffing, uncorroborated skills); optional fusion with semantic and LLM rubric (λ = 0.25) | — |
| `gap.py` | gaps, demand, adjacent skills, learning path, uplift simulator, bullet rewrites with `[X%]` placeholders, interview questions | — |
| `recruiter.py` | rank ≤ 25 resumes, blind mode, near-duplicate detection, CSV | — |
| `fit.py` | eligibility, language, location, deal-breaker gates + 4 weighted dimensions → verdict | — |
| `applications.py` | tracker with status history, dedup key, follow-ups, funnel, outcome → memory | JSON file |
| `profile_memory.py` | `sb://` context tree with L0/L1/L2 layers, scoped BM25 search, import/export/delete | JSON files |
| `datasets.py`, `evaluate.py` | sample + custom datasets, NDCG@5 / MRR / P@3 | files |
| `ai.py` | optional semantic score (embeddings) and evidence-quoting LLM rubric; Groq, NVIDIA NIM, Cloudflare | network, opt-in |

Strengths: deterministic and explainable by default, works with no API key, has an evaluation harness, refuses to
invent numbers, treats resume text as untrusted (injection patterns, quote verification).

Weaknesses for the CareerNexus goal: two separate application trackers (upstream SQLite Kanban at `/api/v1/applications`
and SkillBridge JSON at `/api/v1/skillbridge/applications`), file-based state with non-atomic writes, no job
discovery inside the app, no agent run / approval / audit records, and the only automation lives in an unconfigured
n8n file.

## 4. Runtime and test results (actual)

Environment: Linux container, Python 3.14 via `uv`, Node 22.23.5.

| Check | Command | Result |
|---|---|---|
| Backend deps | `uv sync --extra dev` | ok |
| SkillBridge unit tests | `uv run pytest tests/unit/test_skillbridge.py` | **39 passed** |
| Full backend suite | `uv run pytest` | **2,061 passed, 2 failed, 7 skipped** (144 s). Both failures are `test_pdf_multilingual_flow.py` (A4 and Letter): the rendered PDF's extracted text maps spaces to private-use glyphs, so `'Entry80:'` is not found. Likely a font set missing in this container; upstream code, not SkillBridge. 7 skips are Chromium-dependent |
| SkillBridge evaluation | `uv run python -m app.skillbridge.evaluate` | 7 JDs × 10 resumes, 15 labels: **NDCG@5 0.983, MRR 0.857, P@3 0.619**, adversarial flagged 1/1 (synthetic data only) |
| Frontend deps | `npm ci` | ok |
| Typecheck | `npx tsc --noEmit` | **clean** |
| Lint / format | `npm run lint` | clean |
| Frontend tests | `npx vitest run` | **164 files, 1,680 tests passed** |
| Secret scan | `detect-secrets scan --all-files` + regex for real key formats | only test fixtures and `your-key-here` placeholders; **no live credential found** |
| Personal data scan | grep for the owner's name, phone and email patterns | none found; sample resumes are synthetic |
| Python advisories | `pip-audit -r requirements-lock.txt` | **30 advisories, all in `filelock 4.2.1`** (fixed in 4.3.0) — ISSUE-03 |
| npm advisories | `npm audit` | **1 high: `dompurify` ≤ 3.4.18** (fix available) — ISSUE-04 |
| n8n workflow | static read of every node | not run; no n8n here and no credentials (by design) |

The backend app was not started against real providers, and no LLM or job API was called.

## 5. Classification summary

The per-component status table is in [`IMPLEMENTATION_STATUS.md`](IMPLEMENTATION_STATUS.md). Issues with severity,
evidence and fixes are in [`ISSUES_AND_FIXES.md`](ISSUES_AND_FIXES.md).

## 6. Changes made in this branch

| Change | Why |
|---|---|
| `workflows/job-search-agent.n8n.json` → `workflows/legacy/` + `README.md` | mark it reference-only, record provenance and licence caveat |
| `docs/audit/*`, `docs/architecture/*`, `docs/research/*`, `docs/design/*`, `docs/roadmap/*` | deliverables of this audit |
| `README.md` | CareerNexus positioning and an honest implemented / planned table on top; SkillBridge content kept |
| `AGENTS.md` | CareerNexus safety rules for coding agents (no real applications, no personal data, approvals) |
| `.gitignore` | ignore future CareerNexus runtime data (`apps/backend/data/careernexus/`) and common personal-document folders |
| `THIRD_PARTY_NOTICES.md` | n8n template provenance; research repos reviewed as ideas only |
| `.github/workflows/docker-publish.yml` | manual-only, dry run by default, own image name (ISSUE-01, approved by the owner) |

Not changed on purpose (needs the owner's say-so, see ISSUES_AND_FIXES): Docker build files, dependency versions, upstream `SECURITY.md`,
`FUNDING.yml` and `CODE_OF_CONDUCT.md`.
