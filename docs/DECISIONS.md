# Decisions (MVP build, 2026-11-10)

The owner asked for a simple build ("don't make it complex"), so the MVP keeps the spec's scoring model and leaves out its heavier infrastructure.

1. **Deterministic engine first, no new dependencies.** `app/skillbridge/` uses only the standard library and the base's
   packages. The spec suggests pyahocorasick, rank-bm25, datasketch and so on. They aren't needed at this size: the 66-skill taxonomy
   matches in milliseconds with the base's `keyword_in_text`, and duplicate detection uses exact Jaccard similarity on shingles.
2. **Semantic (`S_sem`) and LLM-rubric components are hooks for now.** `score_resume(..., semantic_score=, llm_rubric_score=)`
   already fuses them (λ = 0.25). They're off until LLM and embedding keys are provided [ASK], and the weights re-normalise without them.
3. **Text in, JSON out. No accounts or Postgres yet.** Phase 1 (auth, tenancy, Postgres-only hosted mode) and the
   Render deployment are deferred. Nothing is deployed or pushed to a remote.
4. **Curated taxonomy, not O\*NET/ESCO yet.** Licences for those sources still need checking first [ASK].
5. **The base v1 ATS score is untouched**, and the inherited tailoring features still work, so v1 and v2 sit side by side.
6. **One plain UI page (`/skillbridge`)** in the base's Swiss style. The two-direction redesign (spec §7) is deferred.
7. **Gap priority scale.** Required and preferred weights are each normalised to 1. For priority they're put on one scale
   (1.0 = an average required skill; preferred counts half). This keeps a JD with 8 required and 2 preferred skills
   from ranking the preferred ones first. This refines the spec §5.5 formula without changing it.

## Update 2026-11-10 (datasets, features, UI)

8. **A separate theme for SkillBridge, not a rewrite of the Swiss style.** The owner asked for a new layout, theme and
   3D icons. Those clash with the inherited Swiss design rules (square corners, no gradients, light only), which the
   upstream guard enforces. SkillBridge pages therefore live in their own route group, `app/(skillbridge)/`, with their own
   stylesheet and light/dark themes (the two spec §7 directions). `scripts/swiss-guard.mjs` skips that group and
   `components/skillbridge/`. The Resume Matcher pages keep their style, so their tests stay valid.
9. **3D icons are original SVGs** (`components/skillbridge/icons3d.tsx`), not 3dicons.co downloads. This avoids fetching
   third-party assets and any licence questions. CC0 3dicons can be swapped in later without code changes elsewhere.
10. **`/` is now the SkillBridge landing page.** The upstream home moved to `/classic`.
11. **Custom datasets live in the file system** (`apps/backend/data/skillbridge/`, git-ignored), not in a database. Phase 1
    (Postgres) would move them. Every write clears the taxonomy, JD and dataset caches, so scoring adapts at once.
12. **Demand is bounded to [0.5, 1.0]** (`0.5 + 0.5 × share of corpus JDs`), so a skill missing from a small corpus
    can't zero out a real gap.
13. **Adjacent skills use pairwise association rules** (support ≥ 2 JDs, confidence ≥ 0.5, lift ≥ 1.2). That is the
    pair-only case of FP-Growth, which is enough for a corpus this size and needs no new dependency.

## Update 2026-11-10 (OpenViking, dossier, ai-job-search)

The owner asked to analyse three repos and fold their features into one app. Each was shallow-cloned and checked.

| Repo | Commit | Licence | What it is | What we took |
|---|---|---|---|---|
| volcengine/OpenViking | `38a083c8` | **AGPL-3.0** (core; some SDK/examples Apache/MIT) | A "context database" for AI agents: one virtual file tree (`viking://`) for knowledge, memory and skills, with L0/L1/L2 summaries per folder and scoped search | **Idea only.** `profile_memory.py`: an `sb://` tree for the profile, preferences and outcome memories, generated L0 abstracts and L1 overviews, scoped BM25 `find`, `ls`/`tree`/`read`, export/import |
| AienTech/dossier | `6773f488` | **AGPL-3.0** | A self-hosted job search app: one profile → tailored documents, job agent, application board, Gmail/Calendar, "never invents experience" | **Ideas only.** One profile that drives everything, profile strength meter, application tracker with status history and funnel dashboard, export / delete everything |
| ai-job-search-dev/ai-job-search | `e9ab29dc` | MIT | A Claude Code workflow: `/setup`, `/scrape`, `/apply`, `/rank`, `/outcome`, `/upskill` | **Ideas (MIT, credited):** eligibility and language gates before scoring, 5-dimension fit with 30/25/15/30 weights and verdict thresholds, deterministic dedup key per posting, follow-up reminders after 10 quiet days, outcomes feeding calibration, an upskill heatmap across tracked jobs |

14. **No AGPL code was copied.** Copying any would turn the whole app (Apache-2.0 today) into AGPL-3.0, which then
    requires publishing the source to anyone who uses a hosted copy. Every feature was re-implemented from the idea.
    If you later want OpenViking itself, run it as a separate server and call its HTTP API. That keeps this code base
    Apache-2.0. Treat that as a licence decision for you to make first.
15. **Not taken:** the LLM drafting and reviewer loops, LaTeX and PDF compilation, Gmail and Calendar sync, portal scrapers
    (JSearch, Adzuna, LinkedIn and others need keys or terms-of-service checks), and the daily job agent. They need LLM or
    third-party API keys, or they send things outside your computer. The inherited Resume Matcher screens already cover
    LLM tailoring and PDF export.
16. **Work-style dimension.** ai-job-search's "behavioral/culture fit" needs an LLM reading. Here it's a deterministic
    overlap between your preferred work-style words and the posting. It's `None` (weight re-normalised) until you set
    them.
17. **Single local user.** The tracker and memory are JSON files in the git-ignored data folder. Accounts and Postgres
    stay in Phase 1.

## Update 2026-11-10 (LLM keys and AI layer)

18. **Keys live only in `apps/backend/.env`** (git-ignored). `.env.example` stays empty. Keys that were briefly in
    `.env.example` and in a local notes file were caught in two local commits. Those commits were rewritten and the old
    objects purged before anything was pushed. A scan of every git object finds no key.
19. **Providers.** Chat and rubric use Groq (`openai/gpt-oss-20b`, rubric `openai/gpt-oss-120b`). Embeddings use NVIDIA
    (`nvidia/nemotron-3.5-embed-1b`). NVIDIA's older embedding models return 404, and batched requests fail
    intermittently, so texts are embedded one per call and cached. The first Cloudflare token was invalid (Cloudflare
    said "1000: Invalid API Token"). A new token works. Cloudflare Workers AI (`@cf/baai/bge-base-en-v1.5` embeddings,
    `@cf/meta/llama-3.1-8b-instruct` chat) is the fallback when NVIDIA or Groq keys are missing, or you can choose it
    with `EMBEDDING_PROVIDER=cloudflare`. Re-calibrate `SEM_LOW/SEM_HIGH` if you switch.
20. **Semantic calibration** `0.15 → 0, 0.55 → 100`, from the sample labels (median cosine 0.20 no / 0.28 maybe / 0.46 strong).
21. **Rubric runs sequentially**, falling back from 120B to 20B on a rate limit, to stay inside Groq's free-tier limits.
22. **Inherited LLM features** use the same Groq settings. Groq accepts `reasoning_effort` only as low/medium/high, so the
    stored setting is `low`.

## Update 2026-12-11 (CareerNexus Phase 2)

23. **LangGraph is deferred; NexusFlow is a native state machine for now.** Every LangGraph release that the 3-day
    dependency cooldown allows (langgraph 1.2.25 with langgraph-checkpoint-sqlite 3.1.3, langsmith ≤ 0.16.10) pulls in
    `orjson 3.13.0`, which has four open advisories (PYSEC-2026-4403 to 4406). The fix moved to a new JSON library on
    2026-12-10, inside the cooldown. Rather than ship known advisories or skip the cooldown, NexusFlow runs a fixed task list
    with SQLite checkpoints. Its state follows LangGraph's checkpointed-state model, so LangGraph can replace the loop
    later without changing the API or the stored data. Revisit after 2026-12-14.
24. **NexusFlow has its own SQLite file** (`data/careernexus/careernexus.db`), so the upstream schema and its migrations
    stay untouched. Tables are created on first use.
25. **Job data lives under `/api/v1/career/...`.** `/jobs` and `/applications` already belong to Resume Matcher's
    job-description store and Kanban tracker; reusing those paths with other ids would be confusing. Runs, approvals,
    schedules and integration status use the paths from the brief.
26. **No automatic submission.** The slice ends with an approval of the application package. The user submits, then
    records it; SUBMITTED needs a confirmation reference. SUBMITTING and APPROVED can't be set by hand.
27. **Core-mode resumes select, they don't write.** Every line comes from the profile and cites its evidence line. The
    validator rejects new numbers, dates, skills, unmapped lines and placeholders. AI rewording passes it too (#31).
28. **The scheduler is opt-in** (`CAREERNEXUS_SCHEDULER=on`), lives inside the API process and uses a database lease for
    single-instance. APScheduler 3.11.3 (stable); 4.x is still a pre-release.
29. **CI on pull requests.** Upstream deliberately has no PR gate; the owner asked for one. Publishing stays manual
    (`docker-publish.yml`, dry run by default). Actions are pinned to commit SHAs.
33. **The Kanban keeps its table; one view instead (owner's choice, replaces step 2 of #32).** Moving the upstream
    Kanban into `careernexus.db` would break its one-transaction job-and-card save and its PostgreSQL option, and its
    automatic "applied" card after every tailoring would count as a submission without evidence. So `/agents` lists
    the Kanban cards read-only and `/tracker` lists the pipeline records read-only; a Kanban column is never treated
    as submission evidence. Staying close to upstream also keeps later Resume Matcher updates easy to merge.
32. **One application store, in two steps (owner's choice).** `cn_applications` in `careernexus.db` is the record for
    applications. Step 1 moves the SkillBridge tracker onto it (old file imported once, then renamed); step 2 moves
    the upstream Kanban. "Applied" set by hand is the person's own statement: it is stored as SUBMITTED with evidence
    marked `self_reported`, and the Command Center says so. Agents still need a confirmation reference.
31. **AI rewording is per run, per bullet, and capped.** Off by default; a run opts in. Only bullets are sent, never the
    name, contact lines or the job description, so no extra profile data reaches the provider. One call per run, guarded
    by a usage row written before the call. A bullet is accepted only if it keeps every number, name, tool and skill and
    adds none; otherwise the original line stays. Cost uses LiteLLM's bundled price list (no network); per-run $0.02 and
    daily $0.25 caps by default. Unpriced (local) models are allowed and reported as such, because one call with 1,500
    output tokens bounds their use.
30. **Licence policy.** A reviewed allowlist (`compliance/license-policy.json`) with per-package exceptions; CI fails on any
    new licence outside it.
34. **Offer evaluation from career-ops (ideas only).** Each match gets a decision from one score-to-action table on the
    existing 0-100 scale (Apply 60+, Consider 45+, else Skip), a posting-legitimacy tier and an evidence-confidence
    tier. A failed gate forces Skip; a suspicious posting forces "Research first" and is never auto-selected. Neither
    changes the fit score. Posting text is matched after an integrity guard removes invisible characters; lines aimed
    at an AI tool are quoted, not removed, and make the posting suspicious. See `docs/research/CAREER_OPS_ANALYSIS.md`.
