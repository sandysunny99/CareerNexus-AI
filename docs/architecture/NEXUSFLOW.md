# NexusFlow (implemented, Phase 2)

NexusFlow is the in-process supervisor that runs CareerNexus workflows. It lives in `apps/backend/app/careernexus/` and
stores everything in one SQLite file, `apps/backend/data/careernexus/careernexus.db` (git-ignored). It needs no keys,
no Redis, no n8n and no extra service. This page describes what exists; the wider design is in
[ARCHITECTURE_V2.md](ARCHITECTURE_V2.md) and [MULTI_AGENT_DESIGN.md](MULTI_AGENT_DESIGN.md).

## Modules

| File | Job |
|---|---|
| `state.py` | `RunState` (typed), run, task and application status enums with their allowed transitions |
| `models.py`, `store.py` | SQLAlchemy tables and the SQLite engine (WAL, foreign keys, busy timeout) |
| `supervisor.py` | The engine: claim, run, retry, time out, validate, checkpoint, park, cancel, resume |
| `workflow.py` | The `discover_and_prepare` task graph and its handlers |
| `job_sources.py`, `jobs.py` | Job Radar adapters (Greenhouse, Lever, Ashby), verification, canonical URLs, dedup |
| `profile.py`, `matching.py` | Versioned profile evidence; SkillBridge fit with eligible / ineligible / unknown |
| `resume_prep.py` | Evidence-backed resume and its validator |
| `approvals.py`, `ledger.py` | Payload-bound approvals; exactly-once guard for side effects |
| `applications.py` | Pipeline application records with checked status changes |
| `scheduler.py`, `runtime.py` | Opt-in APScheduler 3.11 schedules with a single-process lease; process-wide objects |
| `app/routers/careernexus.py` | HTTP API under `/api/v1` |
| `apps/frontend/components/skillbridge/command-center.tsx` | Agent Command Center at `/agents` (SkillBridge theme): runs, tasks, events over SSE, approval inbox with the resume and claim map, watchlist, applications |

## The `discover_and_prepare` workflow

```mermaid
flowchart LR
  P[load_profile] --> D[discover_jobs] --> V[verify_dedupe] --> M[match] --> S[select_opportunity]
  S --> R[prepare_resume] --> C[validate_resume] --> A[request_review]
  A -- approval pending --> W((WAITING_APPROVAL))
  W -- user approves or rejects --> A
```

| Task | Timeout | Retries | Result | Notes |
|---|---|---|---|---|
| load_profile | 15 s | 0 | profile and preference versions | Blocks if there is no profile. Freezes every profile line as evidence. |
| discover_jobs | 120 s | 2 | job ids, per-source report | One GET per board, counted against `remaining_budget.http_requests`. Fails (and retries) only when every source failed. |
| verify_dedupe | 30 s | 0 | candidates, rejected, duplicates | Rejected postings (scam signs, not https, no text) are never matched. |
| match | 120 s | 1 | ranked matches | SkillBridge ATS score + fit; eligibility is three-way. |
| select_opportunity | 15 s | 0 | the best eligible job, or none | `allow_unknown_eligibility` and `min_fit_score` are inputs. Jobs whose application is already in review or later are skipped. |
| prepare_resume | 60 s | 1 | resume version id | Lines are taken from the profile, never written. |
| validate_resume | 30 s | 0 | validation report | A failed validation fails the run; nothing is shown as ready. |
| request_review | 15 s | 0 | approval decision | Creates the approval, then waits. Nothing is submitted. |

## Engine rules

- **States.** Run: QUEUED, RUNNING, WAITING_APPROVAL, BLOCKED, COMPLETED, FAILED, CANCELLED. Task: QUEUED, RUNNING,
  VALIDATING, COMPLETED, WAITING_APPROVAL, RETRYING, FAILED, CANCELLED, BLOCKED. Transitions are checked in `state.py`.
- **Checkpoints.** After every completed task the run state and the task result are committed together and
  `checkpoint_reference` goes up by one. A resumed run skips completed tasks and reuses their stored results.
- **Idempotency.** Each task has the key `<run_id>:<task>`. Handlers are written to be safe to repeat (upserts, "get or
  create"). Side effects must go through `ledger.execute_once`: a STARTED row is committed first, and a restart that finds
  it marks the call UNKNOWN and blocks the run instead of repeating it.
- **Leases.** A worker claims a run with an atomic update and holds a 5-minute lease. A second worker cannot run it while
  the lease is live; an expired lease (crashed worker) can be taken over, and the interrupted task is re-run.
- **Retries and timeouts.** Retries use exponential backoff (2 s, 4 s, 8 s, capped at 30 s). A timed-out task is treated
  as a failed attempt. The timed-out thread is not killed (Python cannot), so handlers must use their own I/O timeouts;
  the HTTP client has a 20-second timeout.
- **Blocked versus failed.** `Blocked` means the user must act (no profile, no sources, expired approval, unknown outcome)
  and is never retried automatically. Errors are stored without stack traces.
- **Cancel** marks the run; a running task finishes its current step and the loop stops before the next one.
- **Deadline.** Each run has `execution_deadline` (30 minutes by default). Resuming after it passed sets a new one.
- **Events.** Every change appends a row to `cn_run_events`. `GET /agents/runs/{id}/events` streams them as server-sent
  events from a cursor, so a reconnecting client misses nothing.

## Approvals

An approval binds the action, job, employer, destination URL, resume version, resume content hash, answers and
attachments. The decision must echo the payload hash the user was shown, and consuming the approval recomputes the hash
from the current data. A changed payload, a second use or an expired approval (3 days) is refused.

## Modes

| Mode | Needs | What it adds |
|---|---|---|
| Core | nothing | Everything above: deterministic matching and resume preparation |
| AI-enhanced | a provider key you configure | SkillBridge's optional semantic and rubric scores (existing). AI resume rewriting is planned and must pass the same validator |
| Connected | a watchlist of public boards | Live job discovery |

A missing key or source turns off only that feature. `GET /integrations/status` reports the modes without calling out.

## Scheduler

`CAREERNEXUS_SCHEDULER=on` starts an APScheduler 3.11 `BackgroundScheduler` with the API and stops it with the API. It is
off by default, and nothing runs at login or in the background otherwise. A lease row (`cn_scheduler_lease`) makes sure only
one process fires schedules. Schedules run at most hourly, with `coalesce` and `max_instances=1`.

## Not built yet

AI rewriting, cost tracking per model call, Gmail and Calendar, company research, a run graph view, Adzuna,
merging the three application trackers, and LangGraph. See [IMPLEMENTATION_GAP_ANALYSIS.md](../audit/IMPLEMENTATION_GAP_ANALYSIS.md).
