# Implementation roadmap

> **Phase 2 status (2026-12-11):** Milestone 0 done; first vertical slice of Milestones 1 to 3 done (API). Next: Agent
> Command Center UI, AI rewriting under the validator with cost tracking, a live smoke test of the boards, and merging
> the application stores. Gap list: [../audit/IMPLEMENTATION_GAP_ANALYSIS.md](../audit/IMPLEMENTATION_GAP_ANALYSIS.md).

One milestone at a time. Each ends with tests that fail if the feature breaks, and a short entry in `docs/PROGRESS.md`.
Nothing here sends a real application during development or tests.

## Milestone A — Baseline (this branch)

Done in `claude/careernexus-architecture-baseline`: audit, status table, issues, research, architecture, design,
roadmap, n8n moved to `workflows/legacy/`, README and AGENTS.md updated.

Remaining A tasks that need the owner's OK (from `docs/audit/ISSUES_AND_FIXES.md`):
1. ISSUE-01 make Docker publish manual-only (or delete it).
2. ISSUE-03/04 bump `filelock` and `dompurify`.
3. ISSUE-02 rename the Compose image; ISSUE-11 replace upstream community files.
4. ISSUE-05 keep or delete the n8n template.

Exit: `pip-audit` and `npm audit` show no high findings; no failing Actions runs on `main`.

## Milestone B — Native orchestration (NexusFlow)

- `app/careernexus/db/`: SQLite models for AgentRun, AgentTask, AgentDecision, ApprovalRequest, ToolExecution, ModelUsage, AuditEvent.
- `app/careernexus/orchestration/`: LangGraph supervisor with a fixed `daily_scan` plan; SQLite checkpointer.
- `app/careernexus/policies/`: action allowlist, approval binding (payload hash), budgets.
- `app/careernexus/scheduler/`: APScheduler 3.11, one instance, idempotency keys.
- LLM gateway wrapper with budgets and usage records (on top of existing LiteLLM layer).
- SSE endpoint for run events.
- Fix ISSUE-07 (atomic writes) while touching storage.

Exit tests: checkpoint recovery after kill; scheduler fires once with two workers configured; budget stop; approval
hash mismatch blocks execution; restart does not repeat a tool execution.

## Milestone C — Job intelligence

- Adapters: Greenhouse, Lever, Ashby, Adzuna, manual import. Recorded-response tests.
- Normalisation (full descriptions), RapidFuzz dedup, freshness checks, scam rules.
- Saved searches derived from `CareerPreference` (no hard-coded "fresher").
- Ranking: gates → FTS5 retrieval → SkillBridge score → optional rubric on top K.
- One week of manual daily scans compared with expectations; measured cost replaces estimates.

## Milestone D — Resume intelligence

- Merge upstream Resume Matcher (ISSUE-08) first.
- CareerEvidence with approve/edit/delete; importer from `sb://` memory.
- Evidence-bound tailoring, change summary, deterministic fact checks, ATS re-score, version history and diff.
- Parsing accuracy fixtures; Docling only if they fail.

## Milestone E — Application lifecycle

- One tracker (ISSUE-06) with ApplicationEvent timeline; importer from both old trackers.
- Approval queue UI; manual-submit handoff (link + files + answers).
- Gmail read-only classification; Calendar interview detection; follow-up reminders.

## Milestone F — Career intelligence

- Skill demand across saved jobs, learning plans, company research with citations, interview lab.

## Milestone G — Premium UI

- CareerNexus navigation and Agent Command Center per `docs/design/UI_UX_BLUEPRINT.md`.

## Milestone H — Quality and release

- Promptfoo injection suites, accessibility checks, dependency and secret scans in a pre-push hook or CI,
  performance on the laptop, beta notes.

## Later

- Browser-assisted form pre-fill where a site allows it (never CAPTCHA or login automation).
- Desktop packaging.

## Not started on purpose

No milestone starts before the previous one's exit tests pass, and none starts without the owner saying go.
