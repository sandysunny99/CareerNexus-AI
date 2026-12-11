# Multi-agent design (NexusFlow)

Status: **design**. Contracts for each agent are in [`AGENT_CONTRACTS.md`](AGENT_CONTRACTS.md).

## 1. Principles

1. **Hub and spoke.** Agents never talk to each other. The Supervisor routes; agents read inputs from shared state
   and return typed outputs.
2. **An agent is a role, not an LLM.** Six of the thirteen agents make no LLM call by default.
3. **Policy beats the planner.** The LLM may propose; deterministic policy decides whether a tool may run.
4. **Everything leaves a record.** Each task, decision, tool call and model call is a row in SQLite.
5. **Bounded.** Every run has a step limit, a time limit and a cost budget.

## 2. Supervisor–worker architecture

```mermaid
flowchart TB
  U([User request / schedule]) --> S{{Nexus Supervisor}}
  S -->|plan| P[Plan: ordered task DAG]
  P --> S
  S --> PR[02 Profile Intelligence]
  S --> JD[03 Job Discovery]
  S --> JV[04 Job Verification]
  S --> AM[05 ATS Matching]
  S --> RI[06 Resume Intelligence]
  S --> CR[07 Company Research]
  S --> OU[08 Outreach]
  S --> AE[09 Application Execution]
  S --> TR[10 Tracking]
  S --> SG[11 Skill Gap]
  S --> IV[12 Interview]
  S --> RV[13 Review & Quality]
  RI --> RV
  OU --> RV
  AE --> RV
  RV --> POL[Policy engine]
  POL -->|needs approval| Q[[Approval queue]]
  Q -->|user approves| AE
  S --> DB[(SQLite state)]
```

LLM use by default: Supervisor (planning only when the request is free text; scheduled runs use a fixed plan),
Profile (extraction), Resume, Company Research, Outreach, Interview, Review (optional second pass).
No LLM by default: Discovery, Verification, ATS Matching (SkillBridge), Application Execution, Tracking (rules first), Skill Gap.

## 3. Graph shape (LangGraph)

- State: `RunState` (Pydantic) holding run id, plan, task results keyed by task id, budget counters, pending approvals.
- Nodes: `plan` → `dispatch` → one node per agent → `collect` → `review` → `policy_gate` → (`interrupt` for approval) → `report`.
- Parallelism: `dispatch` fans out independent tasks (e.g. matching 20 jobs) with `Send`, capped by a semaphore.
- Checkpointer: `SqliteSaver` on `careernexus.db`; thread id = `AgentRun.id`.
- Human-in-the-loop: `interrupt()` at `policy_gate` creates an `ApprovalRequest`; the API resumes the thread with the decision.

## 4. Agent task lifecycle

```mermaid
stateDiagram-v2
  [*] --> queued
  queued --> running: dependencies done & budget ok
  running --> succeeded: output valid
  running --> retrying: transient error
  retrying --> running: backoff elapsed (attempt < max)
  retrying --> failed: attempts exhausted
  running --> failed: invalid output after repair attempt
  running --> waiting_approval: policy requires approval
  waiting_approval --> running: approved
  waiting_approval --> cancelled: rejected / expired / changed
  queued --> cancelled: run cancelled
  running --> cancelled: run cancelled
  succeeded --> [*]
  failed --> [*]
  cancelled --> [*]
```

## 5. Job discovery pipeline

```mermaid
flowchart LR
  A[Saved searches<br/>from profile + preferences] --> B[Source adapters<br/>Greenhouse · Lever · Ashby · Adzuna · imports]
  B --> C[Normalise<br/>JobPosting, full description]
  C --> D[Dedup<br/>source id → URL → fuzzy title+company+location]
  D --> E[Verify<br/>freshness · URL host · scam rules]
  E --> F[Eligibility gates<br/>SkillBridge fit.py]
  F --> G[Retrieve<br/>FTS5 BM25 + optional embeddings]
  G --> H[Score<br/>SkillBridge ATS v2]
  H --> I{Top K?}
  I -->|yes| J[Optional LLM rubric<br/>quotes verified]
  I -->|no| K[Store, not shortlisted]
  J --> L[Ranked shortlist<br/>with reasons + uncertainty]
```

## 6. Resume tailoring pipeline

```mermaid
flowchart LR
  A[Approved profile facts<br/>CareerEvidence] --> C
  B[Job posting + match report<br/>gaps, keywords] --> C
  C[Plan edits<br/>which facts, which keywords are true] --> D[Draft ResumeVersion<br/>LLM, temperature 0]
  D --> E[Deterministic checks<br/>dates · employers · numbers · skills ⊆ evidence]
  E -->|fail| D
  E --> F[Review agent<br/>unsupported claims, tone]
  F --> G[Change summary<br/>edit → reason → evidence id]
  G --> H[ATS re-score + parse round-trip]
  H --> I[[User review in Resume Studio]]
```

A new number, date, employer, title, certification or skill that is not in `CareerEvidence` fails the check outright.

## 7. Memory architecture

```mermaid
flowchart TB
  subgraph Long-term["Long-term (SQLite)"]
    F[Structured facts<br/>Profile, Experience, Skill, Evidence]
    J[Jobs, matches, applications, events]
    O[Outcomes & lessons<br/>reviewed by user]
  end
  subgraph Working["Run-scoped"]
    R[RunState + checkpoints]
  end
  subgraph Index
    X[FTS5 index<br/>facts, jobs]
    V[Embedding cache<br/>content-hash keyed, optional]
  end
  F --> X
  J --> X
  F --> V
  J --> V
  R -->|scoped read| F
  R -->|scoped read| J
  R -->|write proposals| P[[Fact proposals<br/>need user approval]]
  P --> F
```

- Agents get a **scoped view**: e.g. Outreach sees name, headline, top evidence for this job, never phone or address.
- Agents cannot write facts directly; they propose, the user approves.
- "Lessons" from outcomes are shown to the user and only used after acceptance (fixes ISSUE-09 item 7).
- The existing `sb://` tree maps onto these tables; its L0/L1 summaries become cached columns.

## 8. Scheduler execution

```mermaid
sequenceDiagram
  participant S as APScheduler (1 instance)
  participant DB as SQLite
  participant N as NexusFlow
  S->>DB: INSERT AgentRun(idempotency_key = job+date) ON CONFLICT DO NOTHING
  alt new run
    S->>N: start(run_id, fixed plan "daily_scan")
    N->>DB: tasks, results, costs (checkpointed per step)
    N-->>DB: status = succeeded / failed / waiting_approval
  else already exists
    S-->>S: skip (no duplicate run)
  end
  Note over S: misfire_grace_time + coalesce=True:<br/>laptop asleep at 08:00 → one run on wake
```

## 9. Failure recovery

```mermaid
flowchart TB
  E[Error in task] --> T{Type?}
  T -->|transient: 429, 5xx, timeout| R[Retry with exponential backoff + jitter<br/>max 3, respect Retry-After]
  T -->|invalid LLM output| V[One repair prompt with validation errors]
  T -->|budget exceeded| B[Stop task, mark run 'partial', report]
  T -->|policy denied| P[Record decision, skip action]
  T -->|provider down| F[Fallback provider ONLY if user allowed it for this data class]
  R -->|still failing| X[Fail task; dependants cancelled; others continue]
  V -->|still invalid| X
  X --> C[Run ends 'partial'; resume from checkpoint after fix]
```

On restart, runs in `running` are resumed from their last checkpoint; external actions are protected by idempotency keys
so a resumed step never sends twice.

## 10. Supervisor limits (defaults, configurable)

| Limit | Default |
|---|---|
| Steps per run | 60 |
| Wall time per run | 15 min |
| Concurrent tasks | 4 |
| LLM cost per run | $0.10 |
| LLM cost per day / week | $0.25 / $1.50 (from the owner's earlier quota notes) |
| Jobs sent to LLM rubric per run | 5 |
