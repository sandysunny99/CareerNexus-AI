# Third-party notices

SkillBridge ATS is a fork of **Resume Matcher**.

| Component | Source | Commit | Licence | How it is used |
|---|---|---|---|---|
| Resume Matcher (whole codebase) | https://github.com/srbhr/Resume-Matcher | `950b700b3cc84ba8543e954d4212d7c375b09a27` | Apache-2.0 (see `LICENSE`) | Base of this repository. Modified files carry a "Modified for SkillBridge ATS" note (Apache-2.0 §4b). |

## Modified upstream files
- `apps/backend/app/main.py`: mounts the SkillBridge router.
- `apps/backend/app/routers/__init__.py`: exports the SkillBridge router.
- `.gitignore`: allows `.env.example`; ignores `apps/backend/data/skillbridge/`.
- `apps/frontend/app/layout.tsx`: product title and description.
- `apps/frontend/scripts/swiss-guard.mjs`: skips the SkillBridge pages, which have their own theme.
- `apps/frontend/app/(default)/page.tsx`: moved to `app/(default)/classic/page.tsx`.
- `.github/workflows/docker-publish.yml`: manual runs only, dry run by default, own image name (CareerNexus AI, 2026-12-11).
- `README.md`: replaced with the SkillBridge README. The original is kept at `docs/UPSTREAM_README.md`.

## New code (original work, same Apache-2.0 licence)
- `apps/backend/app/skillbridge/**`, `apps/backend/app/routers/skillbridge.py`, `apps/backend/tests/unit/test_skillbridge.py`
- `apps/frontend/app/(skillbridge)/**`, `apps/frontend/components/skillbridge/**` (including the original 3D-style SVG icons), `apps/frontend/lib/api/skillbridge.ts`
- `apps/backend/app/skillbridge/data/samples/**`: synthetic sample datasets written for this project. All people and companies are made up.
- `apps/backend/app/skillbridge/data/taxonomy.json`: a curated skill list written for this project. It does not include O*NET or ESCO data yet.

## Ideas only (no code copied)
The ideas below were re-implemented from scratch. No code was copied from them.
- sliday/resume-job-matcher (no licence): gate first, then evidence-based scoring.
- rohith-chitturi/ResumeIQ (no licence): typed pipeline stages.
- Anjelo-Sherin/smart-resume-analyzer (MIT): hybrid score, alias taxonomy, gap + learning path.
- redmaplewww/easy-resume-review (MIT): deterministic integrity detectors.
- volcengine/OpenViking @ `38a083c8` (AGPL-3.0): context tree with URIs, L0/L1/L2 layers and scoped search → `profile_memory.py`. Ideas only.
- AienTech/dossier @ `6773f488` (AGPL-3.0): one profile driving every application, strength meter, tracker and funnel, export/delete all. Ideas only.
- ai-job-search-dev/ai-job-search @ `e9ab29dc` (MIT, © 2026 Mads Lorentzen): eligibility/language gates, five-dimension fit weights and verdict thresholds, posting dedup key, follow-ups, outcome calibration, upskill heatmap → `fit.py`, `applications.py`. Re-implemented in Python; no source files copied.

## CareerNexus AI additions (2026-12-11)
- `workflows/legacy/job-search-agent.n8n.json`: an n8n community template credited in its own sticky note to
  "@canwe.ai" (canwe-guides.vercel.app/hired/). **No licence was provided with it.** It is kept as a reference for the
  migration to native orchestration and is not offered under this project's Apache-2.0 licence. See
  `workflows/legacy/README.md`.
- Repositories reviewed for the CareerNexus architecture are listed with commits and licences in
  `docs/research/OPEN_SOURCE_RESEARCH.md`. No code was copied from them; AGPL-3.0 projects (OpenViking, dossier,
  career-os) are ideas only.

## New dependencies
None. The SkillBridge engine uses only the Python standard library and the base's existing packages.
