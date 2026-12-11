# Adaptation matrix

> **Phase 2 status (2026-12-11):** adapted so far, as ideas only: LangGraph's checkpointed-state model (MIT) for
> NexusFlow, and the public Greenhouse, Lever and Ashby API documentation for the adapters. No code was copied.

What CareerNexus takes from each reviewed project, how, and when. Complexity: S (< 1 day), M (1–3 days), L (> 3 days).
Sources and licences: [`OPEN_SOURCE_RESEARCH.md`](OPEN_SOURCE_RESEARCH.md).

| Project | Licence | Feature to adapt | Integration method | Stack fit | Infra needed | Security risk | Complexity | Decision | Milestone |
|---|---|---|---|---|---|---|---|---|---|
| Resume-Matcher | Apache-2.0 | upstream fixes since fork | git merge from `upstream` | same code | none | low | M | **Adopt** | before D |
| LangGraph + sqlite checkpointer | MIT | supervisor graph, interrupts, checkpoints | dependency | Python, async | none (SQLite) | low | M | **Adopt** | B |
| APScheduler 3.11 | MIT | daily scans, reminders | dependency, one scheduler in the API process | Python | process must stay up | low | S | **Adopt** | B |
| RapidFuzz | MIT | alias fuzzing, job dedup | dependency | Python wheel | none | low | S | **Adopt** | C |
| Pydantic (existing) | MIT | agent I/O contracts | already present | — | none | — | S | **Adopt** | B |
| PydanticAI | MIT | typed LLM calls | dependency | Python | none | low | M | **Evaluate** | B |
| LiteLLM (existing) | MIT | provider routing, fallbacks, cost | already present | — | none | key handling exists | S | **Keep** | B |
| Ollama | MIT | private local extraction | optional HTTP | already supported | local model, ~4–8 GB RAM | low | S | **Optional** | D |
| Greenhouse / Lever / Ashby APIs | terms of each | job discovery | `JobSourceAdapter` per source | httpx | none | low (public data) | S each | **Adopt** | C |
| Adzuna API | terms | keyword search, India | adapter | httpx | free key | low | S | **Adopt (optional)** | C |
| JobSpy | MIT | multi-board search | optional user-run importer, disabled by default | Python | none | **ToS / IP-ban risk** | S | **Defer; manual opt-in only** | C+ |
| ai-job-search | MIT | company research, salary lookup flow | re-implement | — | none | low | M | **Independently implement** | F |
| dossier | AGPL-3.0 | Gmail/Calendar sync design, desktop packaging | ideas only | — | — | licence | — | **Ideas only** | E |
| career-os | AGPL-3.0 | target-company lists | ideas only | — | — | licence | — | **Ideas only** | C |
| OpenViking | AGPL-3.0 | layered memory | already re-implemented | — | — | licence | — | **Done (ideas)** | — |
| Reactive Resume | MIT | template + schema patterns | re-implement selectively | React | none | low | M | **Reference** | G |
| CareerPulse / jobsync | MIT | CRM fields, funnel analytics | re-implement | — | none | low | S | **Reference** | E |
| JobNavigator | MIT | browser-extension capture | reference | extension | none | medium (extension perms) | L | **Defer** | Later |
| autoresume | Apache-2.0 | LaTeX output | optional | needs TeX | TeX install | low | M | **Defer** | D+ |
| Promptfoo | MIT | injection + quality evals | dev CLI via `npx` | Node | none | low | S | **Adopt (dev)** | H |
| Docling | MIT | better parsing | optional extra | Python, models | ~1–2 GB | low | M | **Defer** | D if parsing tests fail |
| sentence-transformers | Apache-2.0 | local embeddings | optional extra | PyTorch | GBs | low | M | **Defer** | — |
| Langfuse | MIT (core) | tracing UI | separate server | — | server + DB | low | M | **Reject (for now)** | — |
| CrewAI | MIT | role agents | — | overlaps LangGraph | — | — | — | **Reject** | — |
| Prefect / Temporal | Apache-2.0 / MIT | durable workflows | — | — | server | — | — | **Reject (for now)** | — |
| React Flow | MIT | agent graph view | npm dependency | React 19 | none | low | S | **Adopt** | G |
| ECC | MIT | agent dev practices | reference | — | — | — | — | **Reference** | A |

Rules that apply to every row: keep attribution in `THIRD_PARTY_NOTICES.md`; no code from AGPL/GPL/unlicensed
projects; any licence change to CareerNexus itself needs the owner's approval.
