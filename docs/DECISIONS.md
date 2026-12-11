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
