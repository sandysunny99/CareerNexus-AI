# CareerNexus-AI

AI tools for a job search: an explainable ATS resume screener (SkillBridge ATS, below) and an n8n job-search agent
workflow in [`workflows/job-search-agent.n8n.json`](workflows/job-search-agent.n8n.json). The workflow ships with
placeholders only: add your own Adzuna, Anthropic and Google Sheets credentials inside n8n, never in this repo.

API keys go in `apps/backend/.env` (copy `.env.example`), which git ignores.

---

# SkillBridge ATS

LLM-based ATS resume screening and skill-gap analysis platform (M.Tech project).

**For job seekers:** keep one **profile** (imported from your resumes and stored as browsable memory), check whether a job
is worth applying to (**fit check** with eligibility, language, location and deal-breaker gates), **track applications**
with follow-up reminders and outcome memories, and get an **upskill** heatmap across every job you're chasing.

Paste a job description and a resume, or load one of the built-in samples. SkillBridge gives you:
- an **explainable ATS score** (gauge + stacked contributions), with each part, its weight and its points
- a **must-have gate** (minimum years, degree) that shows what decided it
- **matched skills**, each with its level (0–4) and the resume line that proves it
- **skill gaps** in priority order, a **skill radar**, a **weekly learning path** and a **score-uplift simulator**
- **adjacent skills** ("jobs asking for X also ask for Y 75% of the time"), mined from the JD datasets
- **stronger bullet points**: rewrites with `[X%]` placeholders, never invented numbers
- **interview questions** aimed at your gaps
- **job fit**: one resume against every job in the datasets, best fit first
- **recruiter mode**: rank up to 25 resumes, blind mode, duplicate detection, score histogram, CSV export
- **red flags**: keyword stuffing, prompt-injection text, skills listed but never used
- **datasets**: built-in synthetic samples plus your own JDs, resumes, labels and skills. Scoring adapts as soon as you add them,
  and an **evaluation** reports NDCG@5, MRR and Precision@3

The score is deterministic: no API key is needed, and the same input always gives the same result.
Built on [Resume Matcher](https://github.com/srbhr/Resume-Matcher) (Apache-2.0); its LLM tailoring, cover letters
and PDF export are still available under "Resume tailoring". See [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).

## Run it locally (Windows / macOS / Linux)

Requirements: [uv](https://docs.astral.sh/uv/) (installs Python 3.14 for you) and Node.js 22+.

```bash
# terminal 1: backend on :8000
cd apps/backend
uv sync --extra dev
uv run uvicorn app.main:app --port 8000
```

```bash
# terminal 2: frontend on :3000
cd apps/frontend
npm ci
npm run dev
```

Open http://localhost:3000 for the landing page, or http://localhost:3000/skillbridge for the workspace.
The theme button in the top bar switches between light ("paper") and dark ("command centre").
API docs: http://localhost:8000/docs, under "SkillBridge ATS".

## Environment keys

[`.env.example`](.env.example) lists every key with an empty value and a note on what it takes. A copy is at
`apps/backend/.env`, which git ignores. Nothing is required for SkillBridge itself. Fill `LLM_PROVIDER`, `LLM_MODEL` and
`LLM_API_KEY` only for the LLM features. Keep the commented keys (`PORT`, `RELOAD`, `CORS_ORIGINS`, …) commented
unless you need to change them: an empty value there crashes startup.

## AI (optional): semantic match + evidence-checked rubric

Put provider keys in `apps/backend/.env` (git-ignored; see `.env.example`). With `GROQ_API_KEY` and `NVIDIA_API_KEY` set,
SkillBridge turns on:
- a **semantic score** (`S_sem`): NVIDIA `nemotron-3.5-embed-1b` embeddings, best resume line for each job requirement,
  calibrated on the sample labels;
- an **LLM rubric** (Groq `gpt-oss-120b`, falling back to `gpt-oss-20b`): each criterion needs an exact quote from the
  PII-redacted resume. A quote that isn't in the resume scores 0. There are 3 samples, the median is taken, and the rubric
  moves the final score by at most 25%.

Tick **Use AI** in Score a resume or Recruiter. In Recruiter, the rubric runs on the top 5 only. The Datasets tab has an
**AI providers** smoke test. From the command line:
```bash
cd apps/backend
uv run python -m app.skillbridge.ai
```
Set `SKILLBRIDGE_AI=off` to disable the AI layer. Tests never call real providers.

## Datasets

| Where | What |
|---|---|
| `apps/backend/app/skillbridge/data/samples/` | Built-in synthetic data: 6 JDs, 10 resumes, `labels.csv` (2 strong / 1 maybe) |
| `apps/backend/data/skillbridge/` (or `SKILLBRIDGE_DATA_DIR`) | Your custom data, same layout, git-ignored |

The custom folder layout:
```
jds/*.txt          job descriptions  → demand stats, adjacent skills, job fit, evaluation
resumes/*.txt      resumes           → evaluation pool, sample loader, recruiter pool
labels.csv         jd,resume,label   → evaluation (label 0/1/2)
taxonomy.json      {"skills": {"Name": {"aliases": [], "cluster": "", "related": [], "prereqs": [], "hours": 20, "resource": ""}}}
```
Add data from the **Datasets** tab (paste, upload PDF/DOCX/TXT, edit skills as JSON, label pairs), or drop files into the folder
and restart the backend. A custom skill with the same name as a built-in one updates only the fields it sets.

Run the evaluation from the command line:
```bash
cd apps/backend
uv run python -m app.skillbridge.evaluate
```

## API (all under `/api/v1/skillbridge`)

| Method | Path | What it does |
|---|---|---|
| GET/POST | `/profile`, `/profile/import-resume`, `/profile/preferences` | Profile text, strength meter, preferences |
| GET/POST | `/memory/ls`, `/memory/tree`, `/memory/read`, `/memory/find`, `/memory/write`, `/memory/delete`, `/memory/export`, `/memory/import` | Profile memory (sb:// tree, L0/L1/L2) |
| POST | `/fit` | Gates + four dimensions + verdict for your profile vs a job |
| GET/POST/PATCH/DELETE | `/applications`, `/applications/{id}`, `/applications/dashboard`, `/applications/upskill` | Tracker, funnel, follow-ups, upskill heatmap |
| POST | `/demo/load` | Seed a made-up demo profile and three applications |
| POST | `/analyze-jd` | Required/preferred skills, weights, constraints, seniority, JD quality issues |
| POST | `/report` | Candidate report: score, gate, gaps, radar, learning path, uplift, adjacent skills, bullet rewrites, interview questions |
| POST | `/job-fit` | One resume against every dataset JD |
| POST | `/match-jobs` | One resume against JDs you send |
| POST | `/rank`, `/rank/upload` (`?format=csv`) | Recruiter ranking (pasted text or PDF/DOCX files) |
| POST | `/extract-text` | PDF/DOCX to text |
| GET | `/datasets`, `/datasets/items`, `/datasets/evaluate` | Dataset summary, items, ranking metrics |
| POST | `/datasets/custom/text`, `/custom/upload`, `/custom/label`, `/custom/taxonomy`, `/custom/clear` | Manage custom data |

## Tests

```bash
cd apps/backend
uv run pytest tests/unit/test_skillbridge.py
```

## How the score works

Formulas are in [docs/BUILD_SPEC.md §5.4](docs/BUILD_SPEC.md). In short, `S = Σ wₖ·Sₖ` over required skills, preferred skills,
exact keywords, experience, title, education, structure and impact. Weights adapt to the JD. Components that can't be
evaluated are dropped and the rest re-normalised. A skill counts in full when it's used in experience or projects, and 0.6 when
it's only listed. Older use counts for less (`0.5^(months/36)`), and a related skill gets 0.4 credit.
Gap priority = JD weight × demand (from the JD datasets) × gap × (2 if required).

Architecture: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) · progress: [docs/PROGRESS.md](docs/PROGRESS.md) · decisions and the repo analysis: [docs/DECISIONS.md](docs/DECISIONS.md).
