# Cost and infrastructure

All figures are **estimates** from token arithmetic, not measured bills. Prices are Anthropic first-party list prices
per million tokens as published in Anthropic's API reference (snapshot dated 2026-11-03); re-check before relying on them.
Other providers (Groq, NVIDIA NIM, Cloudflare Workers AI, Gemini, OpenRouter, Ollama) are already supported by the
code and can be cheaper or free-tier; their prices were not checked in this audit.

| Model | Input $/MTok | Output $/MTok |
|---|---|---|
| Claude Haiku 5.5 | 0.10 | 0.50 |
| Claude Sonnet 5.5 | 2.00 | 10.00 |
| Claude Opus 5.5 | 4.00 | 20.00 |

Message Batches run at 50% of these prices when results can wait (up to 24 h). Prompt-cache reads are cheaper still.

## Infrastructure

| Item | Needed | Cost |
|---|---|---|
| Laptop running backend + frontend | yes | $0 |
| SQLite | yes | $0 |
| n8n, Redis, Celery, Postgres, vector DB, Kubernetes | **no** | $0 |
| Docker | optional | $0 |
| Cloud hosting | not planned before Milestone H | — |
| Job APIs: Greenhouse, Lever, Ashby | no key | $0 |
| Adzuna | free key | $0 within free limits |
| Gmail / Calendar | OAuth app in the owner's Google account | $0 |

Constraint: scheduled runs happen only while the backend is running. On Windows, start it at logon with Task
Scheduler; APScheduler's misfire grace runs a missed 08:00 job once on wake.

RAM: backend ~300–500 MB, Next.js dev ~500 MB–1 GB. Local models (Ollama) add 4–8 GB and are optional.

## Per-run estimate: daily scan (proposed design)

Assumptions: 50 new postings/day, 5 reach the LLM rubric, the user shortlists 2 for tailoring.

| Step | Model | Tokens (in / out) | Calls | Est. cost |
|---|---|---|---|---|
| Discovery, dedup, verification, gates, ATS v2 score | none | — | — | $0.000 |
| Evidence rubric on top 5 (3 samples each) | Haiku 5.5 | 2,500 / 300 | 15 | $0.006 |
| Tailor resume (2 jobs, user-chosen) | Sonnet 5.5 | 6,000 / 2,000 | 2 | $0.064 |
| Outreach draft (2 jobs) | Haiku 5.5 | 2,000 / 300 | 2 | $0.001 |
| Review agent LLM pass (optional) | Haiku 5.5 | 4,000 / 300 | 2 | $0.001 |
| **Total** | | | | **≈ $0.07 / day** (≈ $2 / month) |

Without tailoring (scan + rubric only): ≈ $0.006 / day. Running tailoring through Batches halves that line.

## Same day under the legacy n8n workflow (for comparison)

Its settings default to a Sonnet-class model (`claude-sonnet-5-5`) for every step.

| Step | Tokens (in / out) | Calls | Est. cost |
|---|---|---|---|
| Score 50 jobs in one call (resume ~2k + 50 × ~150) | 9,500 / 4,000 | 1 | $0.059 |
| Rewrite resume for each of top 10 | 2,600 / 1,500 | 10 | $0.202 |
| Recruiter message for each of top 10 | 300 / 150 | 10 | $0.021 |
| **Total** | | | **≈ $0.28 / day** (≈ $8.50 / month) |

The proposed design is cheaper mainly because scoring is deterministic and tailoring happens only for jobs the user picks.

## Budget controls (to implement in Milestone B)

- Per run $0.10, per day $0.25, per week $1.50 (the owner's earlier quota notes); hard stop, not a warning.
- Per-step model tier in settings (`cheap` / `strong`), so any step can move to a free or local provider.
- Content-hash caches for LLM calls and embeddings; cache hits recorded as $0 in `ModelUsage`.
- The Agent Command Center shows spend by model, step and day from `ModelUsage`, not from estimates.

Measured costs will replace this table after the first week of real runs (Milestone C exit criterion).
