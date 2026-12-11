# SkillBridge ATS architecture

One local application with two user modes (candidate and recruiter) on a shared, deterministic scoring core.
Everything runs on your computer: a FastAPI backend on :8000 and a Next.js frontend on :3000, which proxies `/api`.

```
Browser ── Next.js (apps/frontend) ──/api proxy──► FastAPI (apps/backend)
  /            landing (app/(skillbridge)/page.tsx)
  /skillbridge workspace with a sidebar:
     My job search: Profile · Fit check · Applications · Upskill
     ATS scoring:   Score a resume · Job fit
     Hiring:        Recruiter
     Data:          Datasets
  /dashboard…  inherited Resume Matcher screens (LLM tailoring, PDF), unchanged

FastAPI /api/v1/skillbridge/*  (app/routers/skillbridge.py)
  │
  ├─ profile_memory.py   sb:// context tree (profile / preferences / memories)
  │                      L0 abstract · L1 overview · L2 content; scoped BM25 find;
  │                      import resume → entries; export / import / delete all
  ├─ fit.py              gates (eligibility, language, location, deal-breakers)
  │                      + 4 weighted dimensions → verdict + recommendation
  ├─ applications.py     tracker (status history, dedup key, follow-ups, funnel,
  │                      outcome → memory, calibration), upskill heatmap, demo seed
  │
  ├─ jd_analyzer.py      required/preferred, weights, constraints, seniority, JD quality
  ├─ resume_profile.py   sections, date ranges, skill evidence, recency, proficiency, PII redaction
  ├─ taxonomy.py         curated skills + custom taxonomy merge, alias matching
  ├─ scoring.py          ATS score v2: gate → 8 components → JD-adaptive weights → explanation, red flags
  ├─ gap.py              gaps, demand, adjacent skills, learning path, uplift, bullet rewrites, interview Qs
  ├─ recruiter.py        ranking, blind mode, duplicate detection, pool analytics, CSV
  ├─ datasets.py         sample + custom datasets, cache reload on change
  └─ evaluate.py         NDCG@5 / MRR / P@3 on labelled data
```

## How the pieces connect

1. **The profile is the single source of truth.** Resumes you import are split into memory entries (one per role, project
   and section). `profile_text()` stitches them back into one resume-like text, so the same ATS engine scores either a
   pasted resume or your whole profile. "Use my profile" in Score a resume does exactly that.
2. **Preferences are structured memory** (`sb://preferences/main`). The fit check reads them for its gates and dimensions.
3. **Applications snapshot the fit** when you save them. When an application reaches interview, offer, hire or rejection,
   the tracker writes an experience memory to `sb://memories/outcomes/…`. The dashboard compares fit scores of
   interviews against rejections, which is the start of calibration.
4. **Datasets feed scoring.** The JD corpus sets skill demand and adjacent-skill rules. A custom taxonomy changes skill
   matching. Labels drive the evaluation. Any write clears the caches.

## Storage (all local, git-ignored)

```
apps/backend/data/skillbridge/      (or SKILLBRIDGE_DATA_DIR)
  memory/profile/…/*.json           profile entries
  memory/preferences/main.json
  memory/memories/outcomes/*.json
  applications.json.migrated        old tracker file, kept after its one-time import
  jds/ resumes/ labels.csv taxonomy.json   custom datasets
```

Applications live in the shared CareerNexus store, `apps/backend/data/careernexus/careernexus.db`
(`cn_applications`), with NexusFlow's pipeline records. The inherited Resume Matcher data (SQLite) lives in
`apps/backend/data/` as before. Moving everything to Postgres +
pgvector for hosting is Phase 1 in `BUILD_SPEC.md`.

## Where the ideas came from

See `docs/DECISIONS.md` (repo analysis) and `THIRD_PARTY_NOTICES.md`. No code was copied from the AGPL-3.0 projects.

## CareerNexus additions (2026-12-11)

`apps/backend/app/careernexus/` adds NexusFlow, the supervisor that runs the job workflow end to end on top of the
SkillBridge engine, with its own SQLite file in `data/careernexus/`. It reads the SkillBridge profile memory, calls
`skillbridge.fit.evaluate_fit` for matching, and is served by `app/routers/careernexus.py`. See
[architecture/NEXUSFLOW.md](architecture/NEXUSFLOW.md).
