# Open-source research

Reviewed 2026-12-11. For each repository the HEAD commit and date were read with a shallow `git clone --filter=blob:none`,
and the licence was read from the repository's own licence file. Package versions come from PyPI on the same day.
"Relevant files" lists top-level areas seen in the tree; no third-party code was copied into CareerNexus.

Earlier research (2026-11-10, in `docs/DECISIONS.md` and `THIRD_PARTY_NOTICES.md`) already covered OpenViking, dossier,
ai-job-search, sliday/resume-job-matcher, ResumeIQ, smart-resume-analyzer and easy-resume-review. This file continues
from there and does not repeat those decisions.

## Licence rule for CareerNexus (Apache-2.0)

- MIT, BSD, Apache-2.0, ISC: code may be adapted with attribution in `THIRD_PARTY_NOTICES.md` (Apache-2.0: keep NOTICE files).
- AGPL-3.0 / GPL: **ideas only**. Copying code would make the combined work AGPL/GPL. Running such a project as a
  separate service and calling it over HTTP keeps CareerNexus Apache-2.0, but is still a licence decision for the owner.
- No licence: ideas only.
- Mixed-licence repos (Langfuse `ee/`): use only the MIT part.

## Resume and job-search applications

| Repository | Reviewed commit | Licence | Activity | What it offers | Notes |
|---|---|---|---|---|---|
| [srbhr/Resume-Matcher](https://github.com/srbhr/Resume-Matcher) | `0398de1886` (2026-12-11) | Apache-2.0 | very active | the base of this repo: tailoring, PDF, LiteLLM layer, Kanban tracker, MCP server | 248 commits ahead of our fork point (ISSUE-08) |
| [reactive-resume/reactive-resume](https://github.com/reactive-resume/reactive-resume) | `649d04bc5e` (2026-12-03) | MIT | active | resume editor, templates, live preview, JSON Resume schema | heavy stack (own apps, DB); borrow schema ideas and template patterns, not the app |
| [speedyapply/JobSpy](https://github.com/speedyapply/JobSpy) | `c1be997b61` (2026-11-20) | MIT | active | one Python call to search LinkedIn, Indeed, Glassdoor, Google, ZipRecruiter and others; ships an MCP server | it **scrapes** sites whose terms restrict automated access. Use only as an optional, user-run importer, off by default |
| [Gsync/jobsync](https://github.com/Gsync/jobsync) | `a72fc85c9a` (2026-12-01) | MIT | active | self-hosted tracker, AI matching, MCP | tracker UX reference |
| [vesaias/JobNavigator](https://github.com/vesaias/JobNavigator) | `1c8b9de007` (2026-12-05) | MIT | active | discovery, application prep, browser extension, runner containers | ships `LEGAL_DISCLAIMER.md`; multi-container. Reference for extension-based capture |
| [aadya940/autoresume](https://github.com/aadya940/autoresume) | `c06c3ced0f` (2026-11-29) | Apache-2.0 | active | agent-driven LaTeX resumes | LaTeX path is optional for us; upstream already has PDF templates |
| [tcpsyn/CareerPulse](https://github.com/tcpsyn/CareerPulse) | `629aa992f3` (2026-04-14) | MIT | slowing (last commit 8 months ago) | application CRM, analytics, interview tracking, extension | funnel and CRM field ideas |
| [Shanupower/career-os](https://github.com/Shanupower/career-os) | `586f0e21ee` (2026-07-02) | **AGPL-3.0** | slowing | local-first career automation, company lists, cover letters | ideas only |
| [AienTech/dossier](https://github.com/AienTech/dossier) | `42ebb3c0ec` (2026-12-06) | **AGPL-3.0** | active | one profile → documents, tracker, Gmail/Calendar, desktop app | ideas only (already used, DECISIONS #14) |
| [ai-job-search-dev/ai-job-search](https://github.com/ai-job-search-dev/ai-job-search) | `143aa6c00e` (2026-12-07) | MIT | active | Claude Code workflow: scrape, gates, rank, outcome, upskill, company research, salary lookup | already re-implemented in `fit.py`/`applications.py`; new since last review: `company_research/`, `salary_lookup.py` |

## Agent, orchestration and AI tooling

| Repository / package | Reviewed | Licence | What we would use it for | Verdict |
|---|---|---|---|---|
| [langchain-ai/langgraph](https://github.com/langchain-ai/langgraph) · PyPI `langgraph 1.3.2` | `d2155000d4` (2026-12-11) | MIT | supervisor graph, typed state, interrupts for human approval, durable checkpoints | **Adopt** (embedded, no server) |
| `langgraph-checkpoint-sqlite 3.2.0` | PyPI | MIT | persistent checkpoints in the same SQLite file | **Adopt** |
| [pydantic/pydantic-ai](https://github.com/pydantic/pydantic-ai) · `2.80.0` | `ee6951e38b` (2026-12-11) | MIT | typed LLM calls with validated outputs | **Evaluate** in Milestone B against plain LiteLLM + Pydantic; adopt only if it removes code |
| [agronholm/apscheduler](https://github.com/agronholm/apscheduler) · `3.11.3` | `a37e6c9704` (2026-11-18) | MIT | cron-style scheduling inside the backend | **Adopt 3.11.x**; 4.0 is still alpha (`4.0.0a6`) |
| [BerriAI/litellm](https://github.com/BerriAI/litellm) | `d6199abb76` (2026-12-11) | MIT | provider abstraction | **Already in use** (`litellm==1.108.0` pinned) |
| [ollama/ollama](https://github.com/ollama/ollama) | `41f5fe100f` (2026-12-10) | MIT | local models for private extraction | **Optional**; already supported by upstream LLM layer |
| [huggingface/sentence-transformers](https://github.com/huggingface/sentence-transformers) | `6025f18a10` (2026-12-10) | Apache-2.0 | local embeddings | **Defer**: pulls PyTorch (GBs). Prefer API embeddings already in `ai.py`, or a small ONNX model later |
| [rapidfuzz/RapidFuzz](https://github.com/rapidfuzz/RapidFuzz) | `2d86f71d23` (2026-12-11) | MIT | skill alias fuzzing, job dedup | **Adopt** (small wheel, no deps) |
| [docling-project/docling](https://github.com/docling-project/docling) | `b7d528cc60` (2026-12-10) | MIT | layout-aware PDF/DOCX parsing | **Defer**: heavy models; markitdown already works. Revisit if parsing accuracy tests fail |
| [microsoft/playwright](https://github.com/microsoft/playwright) | `38e4388dba` (2026-12-10) | Apache-2.0 | PDF rendering (in use), later permitted form pre-fill | **In use** for PDF; browser-assisted apply is Milestone "Later" |
| [volcengine/OpenViking](https://github.com/volcengine/OpenViking) | `cfed9571cd` (2026-12-11) | **AGPL-3.0** | layered agent memory | ideas only (already in `profile_memory.py`) |
| [promptfoo/promptfoo](https://github.com/promptfoo/promptfoo) | `0e8c772a9a` (2026-12-10) | MIT | prompt and injection evals, run as a CLI | **Adopt as a dev tool** (not a runtime dependency) |
| [langfuse/langfuse](https://github.com/langfuse/langfuse) | `7960405b5c` (2026-12-10) | MIT core, `ee/` separate | LLM tracing | **Reject for now**: needs its own server + DB. Our `ModelUsage` / `AgentRun` tables cover cost and traces locally |
| [affaan-m/ECC](https://github.com/affaan-m/ECC) | `4adeee6732` (2026-11-19) | MIT | Claude Code practices and skills | **Reference** for repo agent files only |
| CrewAI · PyPI `crewai 1.15.51` | PyPI | MIT | role-based agents | **Reject**: overlaps LangGraph, less control over deterministic policy steps |
| Prefect · PyPI `prefect 3.9.8` | PyPI | Apache-2.0 | workflow server and UI | **Defer**: separate server process; not needed for one user |
| Temporal | — | MIT | durable distributed workflows | **Reject** for now: cluster to run |

## Job sources (official interfaces)

| Source | Interface | Auth | Notes |
|---|---|---|---|
| Greenhouse | Job Board API `GET boards-api.greenhouse.io/v1/boards/{board_token}/jobs?content=true` ([docs](https://developers.greenhouse.io/job-board.html)) | none for GET | per company board token; full HTML description with `content=true` |
| Lever | Postings API `GET api.lever.co/v0/postings/{site}?mode=json` (EU: `api.eu.lever.co`) ([README](https://github.com/lever/postings-api)) | none for GET | application POST needs the employer's key: **never** used by CareerNexus |
| Ashby | Job Postings API `GET api.ashbyhq.com/posting-api/job-board/{board}` ([docs](https://developers.ashbyhq.com/docs/public-job-posting-api)) | none | optional compensation data |
| Adzuna | REST search API | app id + key (free tier) | already used by the n8n template; country `in` supported |
| Remotive | public remote-jobs API | none | check its terms on attribution and request rate before enabling |
| LinkedIn, Naukri, Indeed, Foundit, Wellfound, Instahyre | no open job-search API for individuals | — | **manual import** (paste, file, email alerts) only; no scraping, no login automation |
| Gmail | Google API, read-only label scope | OAuth | job alerts and replies, Milestone E |

## Additional finds worth a look later

- **JSON Resume** schema (MIT): a neutral export format for `ResumeVersion`.
- **SQLite FTS5**: built into Python's `sqlite3` on most builds; gives BM25 search without a new dependency.
- **React Flow / xyflow** (MIT) for the agent graph view; **Apache ECharts** (Apache-2.0) only if the existing charts fall short.
