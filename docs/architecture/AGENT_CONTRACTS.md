# Agent contracts

> **Phase 2 status (2026-12-11):** the first contracts are implemented as NexusFlow tasks (`workflow.py`): profile,
> Job Radar (discover, verify/dedupe), match, select, resume prepare and validate, review. Each returns a structured
> result with a `summary`. See [NEXUSFLOW.md](NEXUSFLOW.md) for timeouts, retries and validators.

Status: **design**. Every agent implements the same envelope; the table per agent fills in the specifics.

## Common envelope

```python
class AgentTaskIn(BaseModel):
    run_id: str
    task_id: str
    agent_id: str               # e.g. "ats_matching"
    idempotency_key: str        # hash(agent_id, inputs, profile_version)
    inputs: dict                # validated against the agent's InputModel
    budget: Budget              # max_usd, max_tokens, max_seconds
    scope: list[str]            # data classes the agent may read

class AgentTaskOut(BaseModel):
    task_id: str
    status: Literal["succeeded", "failed", "needs_approval", "skipped"]
    output: dict | None         # validated against the agent's OutputModel
    evidence: list[EvidenceRef] # what supports each claim
    proposals: list[Proposal]   # fact changes or external actions; never applied by the agent
    usage: ModelUsage | None
    errors: list[str]
```

Data classes for `scope`: `profile.public` (name, headline, skills, evidence text), `profile.contact` (email, phone,
location), `jobs`, `applications`, `email.inbox` (read-only), `documents`.

Default retry: 3 attempts, exponential backoff (1 s, 4 s, 16 s, jitter), transient errors only.

## Agents

| # | Agent id | Input → Output | Tools allowed | Scope | LLM | Timeout | Budget | Evidence rule | On failure | Evaluated by |
|---|---|---|---|---|---|---|---|---|---|---|
| 01 | `supervisor` | goal / schedule → plan DAG, final report | dispatch, read state | all (metadata) | free-text goals only, cheap model | 30 s plan | $0.01 | plan cites task ids | fall back to fixed plan | plan validity tests |
| 02 | `profile` | documents → fact proposals, missing-info report | parse docs, LLM extract | documents, profile.* | yes, cheap model | 120 s | $0.02/doc | every fact has a source span | keep doc, mark "needs manual" | extraction F1 on fixtures |
| 03 | `discovery` | saved search → `JobPosting[]` | job-source adapters (GET only) | jobs | no | 60 s/source | $0 | source id + URL + retrieved_at | skip source, record health | adapter contract tests |
| 04 | `verification` | postings → flags, dedup groups, freshness | HEAD/GET posting URL, rules | jobs | no | 30 s | $0 | rule id per flag | mark "unverified" | labelled scam/dup fixtures |
| 05 | `ats_matching` | profile + posting → `JobMatch` | SkillBridge scoring, fit, gaps; optional rubric | profile.public, jobs | rubric only, top K | 20 s | $0.01/job | quotes verified against resume text | deterministic score only | NDCG/MRR/P@K |
| 06 | `resume` | facts + posting + match → `ResumeVersion` draft + change summary | LLM, PDF render | profile.public, jobs | yes, strong model | 120 s | $0.05 | each change → evidence id | no draft; report | factual-consistency checks |
| 07 | `company_research` | employer → brief with citations | GET public pages (allowlist), search | jobs | yes, cheap | 90 s | $0.02 | URL + retrieved_at per claim | brief marked partial | citation coverage |
| 08 | `outreach` | match + brief → message drafts | LLM | profile.public, jobs | yes | 60 s | $0.01 | claims ⊆ evidence | no draft | review checks |
| 09 | `application` | approved package → handoff or submission record | open link, prepare files; submit only via approved, supported path | profile.*, applications | no | 60 s | $0 | `ApprovalRequest` id | stop; never retry a submit blindly | simulated-tool tests |
| 10 | `tracking` | inbox items → `ApplicationEvent` proposals | Gmail read-only | email.inbox, applications | rules first; LLM only for ambiguous | 60 s | $0.01 | message id | leave as "unclassified" | labelled email fixtures |
| 11 | `skill_gap` | saved jobs + profile → demand, gaps, plan | SkillBridge gap, upskill | profile.public, jobs | no | 30 s | $0 | job ids per skill | — | unit tests |
| 12 | `interview` | resume version + posting + brief → question set, feedback | LLM | profile.public, jobs | yes | 90 s | $0.02 | question → source (JD line / resume line) | fewer questions | review checks |
| 13 | `review` | any artefact → pass/fail + findings | deterministic validators, optional LLM | artefact + evidence | optional | 60 s | $0.01 | finding → rule id | fail closed | injection + hallucination suites |

## Invariants checked in code (not by an LLM)

- Outputs parse into the agent's `OutputModel`; unknown fields rejected.
- No agent output contains `profile.contact` data unless its scope includes it.
- Any `Proposal` of kind `external_action` goes to the policy engine; agents hold no network clients for sending.
- `application` refuses to act without an `ApprovalRequest` in state `approved` whose content hash equals the current package hash.
