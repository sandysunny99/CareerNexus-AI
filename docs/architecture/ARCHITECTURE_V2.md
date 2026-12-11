# CareerNexus AI — Architecture v2

Status: **design, not implemented**. The current, working system is described in [`../ARCHITECTURE.md`](../ARCHITECTURE.md)
(SkillBridge ATS on Resume Matcher). This document describes where it goes next.

## 1. Goals and constraints

- **Better applications, not more.** Every outgoing artefact is evidence-backed and approved by the user.
- **Local-first, one user, one laptop (Windows first).** No Redis, Celery, Kubernetes, n8n or mandatory Postgres.
- **Deterministic first.** Filtering, dedup, eligibility, scoring and policy are plain code. LLMs are used where
  language is the job (extraction, tailoring, drafting) and every LLM output is validated.
- **Low running cost.** Most runs make zero or few LLM calls; budgets are enforced per run.
- **Reuse.** SkillBridge stays the intelligence core. Upstream Resume Matcher keeps tailoring and PDF export.

## 2. System architecture

```mermaid
flowchart LR
  subgraph Browser
    UI[Next.js workspace<br/>apps/frontend]
  end
  subgraph Backend["FastAPI process (apps/backend)"]
    API[Routers<br/>/api/v1/*]
    SSE["SSE stream<br/>/api/v1/runs/:id/events"]
    NF[NexusFlow<br/>LangGraph supervisor]
    SCH[APScheduler<br/>single instance]
    POL[Policy engine<br/>deterministic]
    SB[SkillBridge engine<br/>scoring · gaps · fit]
    RM[Resume Matcher services<br/>tailoring · PDF]
    ADP[Integration adapters<br/>job sources · Gmail]
    LLM[LLM gateway<br/>LiteLLM + budgets]
  end
  DB[(SQLite<br/>careernexus.db<br/>+ checkpoints + FTS5)]
  FILES[(Local files<br/>PDF exports, uploads)]
  EXT[(Job APIs · LLM providers · Gmail)]

  UI -- REST --> API
  UI -- EventSource --> SSE
  API --> NF
  SCH --> NF
  NF --> POL
  NF --> SB
  NF --> RM
  NF --> ADP
  NF --> LLM
  POL --> DB
  NF --> DB
  SB --> DB
  RM --> FILES
  ADP --> EXT
  LLM --> EXT
```

## 3. Modules (product view)

| Module | Built on | New work |
|---|---|---|
| **Profile** | `profile_memory.py`, resume import | evidence records per fact, approve/edit/delete facts, personas |
| **Resume Studio** | upstream tailoring + PDF, SkillBridge bullet rewrites | versioning, diff, change summary bound to evidence |
| **Job Radar** | — | source adapters, normalisation, dedup, freshness, ranking |
| **ATS Intelligence** | SkillBridge `scoring.py`, `fit.py`, `gap.py` | hybrid retrieval, uncertainty, calibration |
| **Apply** | — | application packages, approval queue, manual-submit handoff |
| **Tracker** | two existing trackers | one SQLite model, Gmail-based status, reminders |
| **Growth / Interview Lab** | `gap.py` learning path, interview questions | market demand over saved jobs, company-specific prep |
| **Agent Command Center** | — | runs, tasks, approvals, costs, pause/resume/cancel |

## 4. Orchestration decision

**LangGraph embedded in the FastAPI process, APScheduler for time triggers, SQLite for everything persistent.**

| Option | Why not (now) |
|---|---|
| Keep n8n | extra service, credentials in two places, no shared state with SkillBridge, hard to test |
| CrewAI | free-form agent chat; we need deterministic policy steps and explicit routing |
| Prefect / Temporal | a server to run and update; durable state is covered by LangGraph's SQLite checkpointer |
| Plain asyncio state machine | viable fallback. LangGraph is chosen for interrupts (human approval) and checkpoints we would otherwise write ourselves. If LangGraph adds friction in Milestone B, the agent contracts below work unchanged over a hand-written state machine |

Rules:
- One scheduler instance. Run uvicorn with a single worker, or start the scheduler only where `CAREERNEXUS_SCHEDULER=1`.
- Checkpoints are never in memory for scheduled runs.
- Every external side effect goes through the policy engine and is recorded as a `ToolExecution`.

## 5. Deployment architecture (local)

```mermaid
flowchart TB
  subgraph Laptop["Owner's laptop (Windows)"]
    subgraph Proc1["uvicorn :8000 (1 worker)"]
      A[FastAPI + NexusFlow + APScheduler]
    end
    subgraph Proc2["next dev / next start :3000"]
      B[Next.js]
    end
    D[(apps/backend/data/<br/>careernexus.db · resume_matcher.db · exports)]
    E[".env (git-ignored keys)"]
    T["Windows Task Scheduler (optional):<br/>start backend at logon"]
  end
  B -->|/api proxy| A
  A --> D
  A --> E
  T --> Proc1
  A -->|HTTPS| X[(Job APIs, LLM APIs, Gmail)]
```

Docker remains optional (the existing image). No cloud deployment is planned for Milestones A–G.

## 6. What stays, changes, goes

| Keep | Change | Retire |
|---|---|---|
| SkillBridge engine, evaluation harness | SkillBridge JSON stores → SQLite (with import) | n8n as a runtime (kept in `workflows/legacy/` as reference) |
| Upstream tailoring, PDF, LLM layer, host guard | two trackers → one | Google Sheets as the system of record (export only) |
| Next.js app and its tests | navigation → CareerNexus modules | — |

Detailed designs: [`MULTI_AGENT_DESIGN.md`](MULTI_AGENT_DESIGN.md) · [`AGENT_CONTRACTS.md`](AGENT_CONTRACTS.md) ·
[`DATA_MODEL.md`](DATA_MODEL.md) · [`N8N_MIGRATION_PLAN.md`](N8N_MIGRATION_PLAN.md) ·
[`SECURITY_AND_PRIVACY.md`](SECURITY_AND_PRIVACY.md) · [`INTEGRATION_CONTRACTS.md`](INTEGRATION_CONTRACTS.md).
