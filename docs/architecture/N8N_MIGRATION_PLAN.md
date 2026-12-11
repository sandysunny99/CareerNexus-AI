# n8n → NexusFlow migration plan

> **Phase 2 status (2026-12-11):** n8n's Adzuna search, Claude scoring and tailoring steps are replaced in-app by
> Job Radar (Greenhouse, Lever, Ashby), SkillBridge matching and the evidence-backed resume. Adzuna, outreach
> messages, the Google Sheet log, follow-ups and the weekly lesson are not migrated yet. n8n stays optional legacy.

Source: [`workflows/legacy/job-search-agent.n8n.json`](../../workflows/legacy/job-search-agent.n8n.json) (read 2026-12-11; never executed here).
The workflow has 21 nodes in three branches off one daily 08:00 trigger (time zone Asia/Kolkata).

## Node-by-node matrix

| n8n node | What it does now | Python replacement | Dependencies | Tests | Migration risk |
|---|---|---|---|---|---|
| Every morning at 8 | cron 08:00 IST | APScheduler `CronTrigger(hour=8, timezone="Asia/Kolkata")`, `coalesce=True`, `misfire_grace_time=6h` | APScheduler 3.11 | scheduler duplication test, misfire test | laptop asleep at 08:00 → run on wake (intended) |
| Run now (test) | manual trigger | `POST /api/v1/runs {"plan": "daily_scan"}` + UI button | FastAPI | API test | none |
| Your settings | hard-coded `what=fresher`, `where=India`, resume text, top 10, follow-up 5 days, Adzuna id, Sheet id, model | `CareerPreference` + saved searches generated from the profile; keys in `.env` | DB | preference → query tests | **behaviour change**: no more "fresher" default |
| 1 New fresher jobs (last 24 h) | Adzuna search, 50 results, `max_days_old=1` | `AdzunaAdapter` + Greenhouse/Lever/Ashby adapters | httpx | recorded-response contract tests | Adzuna key needed for that source only |
| 1 Clean the list | dedup by title+company; cut description to 500 chars; load "lessons" | `normalise()` keeps full description; dedup by source id → URL → RapidFuzz key across all stored jobs | RapidFuzz | dedup fixtures | none |
| 2 Claude: score each job vs my resume | one LLM call scores up to 50 jobs | **SkillBridge ATS v2 + fit gates (no LLM)**; optional rubric for top 5 | SkillBridge | NDCG regression | scores differ from Claude's; that is the point |
| 2 Keep the top 10 | parse JSON from text by slicing braces; sort; keep N | rank in SQL; shortlist size from preferences | — | unit | none |
| 3 Claude: rewrite my resume for this job | full rewrite per job | Resume agent on approved facts only, change summary, checks | LLM | factual checks | cost: only for jobs the user shortlists, not all 10 |
| 4 Claude: write the recruiter message | 3-line message | Outreach agent draft → approval queue | LLM | review checks | none |
| 6 Make the sheet row | index-joins three outputs | `Application(status="preparing")` rows keyed by job id | DB | unit | fixes index mis-join bug |
| 6 Track it all in one sheet | append to Google Sheet | SQLite; optional CSV/Sheets **export** | — | export test | Sheet stops being source of truth |
| 5 Read the sheet | read all rows | SQL query | — | — | none |
| 5 No reply in 5 days? | filter Applied, no reply, ≥ N days | `follow_up_due()` (exists in SkillBridge, 10 days default) | — | unit | align default (5 vs 10) with owner |
| 5 Claude: write the follow-up | 2-line follow-up | Outreach agent, approval queue | LLM | review | none |
| 5 Put the follow-up in the sheet / Update the row | write back by `row_number` | `ApplicationEvent(kind="follow_up_drafted")` | DB | unit | none |
| 7 Is it Sunday? | weekday check | separate `CronTrigger(day_of_week="sun", hour=8)` | APScheduler | — | none |
| 7 Read the sheet | read rows | SQL | — | — | none |
| 7 Claude: who replied, and why | LLM summary of replies | deterministic funnel stats first; optional LLM narrative | — | stats unit tests | small samples: say "not enough data" below N=20 |
| 7 Teach node 2 | writes "lessons" into static data used by scoring prompt | `Lesson` proposals shown to user; accepted lessons adjust preference weights within bounds | DB | bounds test | removes unreviewed feedback loop |
| Note 20 | sticky note | — | — | — | — |

## Order of work

1. Data model + adapters (no scheduler): run "daily_scan" by hand, compare output with what n8n would have produced on the same day's Adzuna data.
2. Add scheduler with idempotency keys; keep n8n **inactive** (it already is).
3. Drafting agents behind the approval queue.
4. Weekly review.
5. Parity reached when steps 1–4 pass their tests and one week of manual runs looks right to the owner. Then the
   legacy JSON can be deleted (owner's decision; see ISSUE-05).

n8n is no longer a runtime requirement from this branch on: README and architecture docs say so.
