# Data model

> **Phase 2 status (2026-12-11):** the NexusFlow subset is implemented in `apps/backend/app/careernexus/models.py`
> as `cn_*` tables in `data/careernexus/careernexus.db`: runs, tasks, run events, tool executions, approvals, job
> sources, job postings, job matches, career evidence, resume versions, pipeline applications, schedules and the
> scheduler lease. Model-usage and Gmail/Calendar tables are not built yet. Field-level detail: the model file.

Status: **design**. One SQLite file, `apps/backend/data/careernexus/careernexus.db` (git-ignored), WAL mode,
SQLAlchemy 2 models next to the upstream ones. The upstream `resume_matcher.db` stays as is until Milestone E merges
the trackers.

## Entity relationships

```mermaid
erDiagram
  CandidateProfile ||--o{ CareerEvidence : has
  CandidateProfile ||--o{ Experience : has
  CandidateProfile ||--o{ Project : has
  CandidateProfile ||--o{ Certification : has
  CandidateProfile ||--o{ CareerPreference : has
  CandidateProfile ||--o{ Skill : claims
  Skill }o--o{ CareerEvidence : "supported by"
  Experience ||--o{ CareerEvidence : sources
  Project ||--o{ CareerEvidence : sources
  Company ||--o{ JobPosting : posts
  JobSource ||--o{ JobPosting : provides
  JobPosting ||--o{ JobMatch : scored_in
  CandidateProfile ||--o{ JobMatch : for
  JobPosting ||--o{ ResumeVersion : tailored_for
  ResumeVersion ||--o{ CareerEvidence : cites
  JobPosting ||--o{ Application : target
  ResumeVersion ||--o{ Application : used_in
  Application ||--o{ ApplicationEvent : timeline
  Application ||--o{ Interview : has
  AgentRun ||--o{ AgentTask : contains
  AgentTask ||--o{ AgentDecision : records
  AgentTask ||--o{ ToolExecution : performs
  AgentTask ||--o{ ModelUsage : spends
  AgentRun ||--o{ ApprovalRequest : raises
  ApprovalRequest ||--o| ToolExecution : authorises
  CandidateProfile ||--o{ LearningRecommendation : gets
  AuditEvent }o--|| AgentRun : "may reference"
```

## Key fields

| Entity | Key fields | Notes |
|---|---|---|
| CandidateProfile | id, display_name, headline, personas (JSON), version | single row for single user; `version` bumps on approved fact change |
| CareerEvidence | id, profile_id, kind (resume_line, project_link, cert, manual), text, source_doc, span, approved_at | the only thing a tailored resume may cite |
| Skill | id, name, canonical (taxonomy id), proficiency 0–4, last_used, evidence ids | from SkillBridge `resume_profile.py` |
| Experience / Project / Certification | dates, employer/issuer, title, description, approved | dates as `YYYY-MM`; unknown kept null, never guessed |
| CareerPreference | roles, locations, remote, seniority, salary floor, deal_breakers, languages, work_rights | replaces `sb://preferences/main` |
| Company | id, name, domains, ats_board (greenhouse/lever/ashby token) | |
| JobSource | id, kind, config (JSON), health, last_ok_at | |
| JobPosting | id, source_id, external_id, url, title, company_id, location, remote, description (full), salary, posted_at, retrieved_at, content_hash, status (active/expired/unknown), dedup_group | unique (source_id, external_id) |
| JobMatch | posting_id, profile_version, score, components (JSON), gate, gaps, uncertainty, rubric (JSON, nullable) | recomputed when profile version changes |
| ResumeVersion | id, posting_id (nullable = master), content (JSON Resume-like), change_summary, evidence ids, parent_id, pdf_path | |
| Application | id, posting_id, resume_version_id, status, dedup_key, created_at | status: saved, shortlisted, preparing, approved, submitted, interviewing, offer, rejected, withdrawn |
| ApplicationEvent | application_id, kind, at, source (user/gmail/agent), payload | append-only |
| Interview | application_id, at, kind, notes, prep_set_id | |
| AgentRun | id, plan, trigger (user/schedule), idempotency_key (unique), status, started/ended, cost_usd | |
| AgentTask | id, run_id, agent_id, inputs_hash, status, attempts, error | |
| AgentDecision | task_id, decision, reason, evidence | |
| ApprovalRequest | id, run_id, action, destination, payload_hash, payload (JSON), status, decided_at, expires_at | see SECURITY_AND_PRIVACY |
| ToolExecution | id, task_id, tool, args_redacted, approval_id, idempotency_key (unique), result, at | |
| ModelUsage | task_id, provider, model, input_tokens, output_tokens, cost_usd, cached | |
| LearningRecommendation | skill, reason (job ids), hours, status | |
| AuditEvent | at, actor, kind, ref, details_redacted | append-only |

## Search

- FTS5 virtual tables over `CareerEvidence.text` and `JobPosting(title, description)`; BM25 ranking built in.
- Embeddings (optional): table `Embedding(content_hash, model, vector BLOB)`; computed lazily, reused by hash.
- No vector database.

## Migration from today's stores

| From | To | How |
|---|---|---|
| `data/skillbridge/memory/**.json` (`sb://` tree) | Profile tables + CareerEvidence | one-time importer, dry-run report first; JSON left in place |
| `data/skillbridge/applications.json` | `cn_applications` (history kept on the row) | **Done:** imported once at startup, keeps ids, dedup key, notes, deadline, fit and history; the file is renamed `.migrated` |
| upstream SQLite `applications` (Kanban) | stays in place | Not migrated (owner's choice, DECISIONS #33); read-only view on `/agents` |
| Google Sheet (n8n) | Application | optional CSV import |

Export: full JSON export and "delete everything" stay available (SkillBridge already has both for memory).
