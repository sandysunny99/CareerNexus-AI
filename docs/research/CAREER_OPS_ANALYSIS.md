# career-ops: what CareerNexus takes from it

Reviewed 2026-12-17: [career-ops-hq/career-ops](https://github.com/career-ops-hq/career-ops) @ `1f2d03d8` (v2.0.0,
MIT, © 2026 Santiago Fernández de Valderrama).

## What it is

A local-first job-search system run from an AI coding CLI (Claude Code, Codex, Gemini and others). The logic lives
in Markdown prompt files (`modes/*.md`); about 250 Node scripts at the repo root do the zero-token work (board scans,
liveness checks, tracker merges, PDF rendering). Plain files are the source of truth (`data/applications.md`,
`reports/NNN-*.md`); SQLite is only a derived index. It never submits an application. About 5,900 files.

## Is it useful to CareerNexus?

Yes, for ideas, not for code. The two projects make different bets:

| | career-ops | CareerNexus |
|---|---|---|
| Runtime | an AI CLI reads prompt files; every evaluation is an LLM call | FastAPI + Next.js; deterministic scoring by default, LLM optional and capped |
| Store | Markdown files canonical | SQLite (`careernexus.db`) canonical |
| Language | Node `.mjs` | Python + TypeScript |
| Scale of rules | ~1,200 lines of prompt for one evaluation | code + tests |

Porting its scripts would mean a second runtime and a second store, which CareerNexus decided against (DECISIONS
#32, #33). Its rules, though, are well tested in the field and several fill real gaps here.

## Adopted in this change (re-implemented in Python, no code copied)

| Idea in career-ops | Where it lives there | CareerNexus version |
|---|---|---|
| One score-to-action table; a hard stop forces Skip, a suspicious posting forces "Research first", neither moves the number | `lib/score-action.mjs` | `evaluation.BANDS`, `decision_for()`, on the existing 0-100 fit scale (75 / 60 / 45 match the SkillBridge verdicts, so no second scale) |
| Posting legitimacy, three tiers, weighted signals, framed as prioritisation and never as an accusation | `modes/_shared.md` Block G | `evaluation.legitimacy()`: verification result, posting age (softer for board APIs), tech specificity, entry-level title with 5+ years, reposts in 90 days, salary stated, integrity guard |
| Evidence confidence: each dimension supported / partial / unknown, tier rules, up to three checks that could change the decision; missing evidence is never a neutral score | `modes/_shared.md` | `evaluation.evidence()` over technical, experience, work style, career and the eligibility gates |
| Posting integrity guard: job text is data, never instructions; strip invisible characters, quote instruction-shaped lines | `posting-guard.mjs` (from MadsLorentzen/ai-job-search) | `evaluation.guard_text()`, text only; matching runs on the cleaned copy |

In the workflow: the match step stores the evaluation with each match; select never auto-picks a "Research first"
posting and says how many it held back; the Command Center shows Decision, Posting (legitimacy, with the concerning
signals on hover) and Evidence (with the gaps on hover).

## Already here, so not adopted

- Never auto-submit, human approval: NexusFlow approvals (DECISIONS #26).
- Eligibility, language, location and deal-breaker gates: `skillbridge/fit.py` (from ai-job-search, the same source
  career-ops credits).
- Target-role ("archetype") fit: the `career` dimension already compares the title with the profile's target roles.
- Never invent facts in resumes: the claim-map validator (DECISIONS #27).
- Board scanning of Greenhouse, Lever, Ashby; dedup by source id and canonical URL.

## Worth doing later (not in this change)

1. Follow-up cadence and reply tracking (`followup-cadence.mjs`): reminders on `cn_applications` by status age.
2. Outcome calibration (`calibrate.mjs`): compare past decisions with outcomes to tune the band floors.
3. Liveness check before preparing a resume (`check-liveness.mjs`): re-fetch the posting and stop if closed. Needs
   network from the backend, which the scheduler already has.
4. Hidden-HTML detection in the guard (`display:none`, tiny fonts) inside `job_sources.html_to_text`.
5. Agency/recruiter confirmation gate before any write.

## Not adopted

- Markdown files as the canonical store and the self-updater: conflicts with the one-store decision.
- Prompt-file evaluation of every posting: costs an LLM call per job; CareerNexus keeps deterministic scoring by
  default (AGENTS.md).
- Its multi-CLI plugin directories, Go dashboard and LaTeX pipeline: out of scope.
