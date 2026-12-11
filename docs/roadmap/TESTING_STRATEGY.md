# Testing strategy

## 1. Baseline results (2026-12-11, Linux container, Python 3.14, Node 22.23.5)

| Suite | Result | Status |
|---|---|---|
| Backend `uv run pytest` | 2,061 passed, **2 failed**, 7 skipped, 2 deselected (144 s) | failed: `tests/integration/test_pdf_multilingual_flow.py` (A4, Letter) — extracted PDF text has private-use glyphs where spaces should be; environment fonts suspected, not yet confirmed |
| SkillBridge unit | 39 passed | passed |
| SkillBridge evaluation | NDCG@5 0.983, MRR 0.857, P@3 0.619, adversarial 1/1 | passed (synthetic data) |
| Frontend `tsc --noEmit` | clean | passed |
| Frontend `npm run lint` | clean | passed |
| Frontend `vitest run` | 164 files, 1,680 tests passed | passed |
| `pip-audit` (lockfile) | 30 advisories in `filelock 4.2.1` | failed |
| `npm audit` | 1 high (`dompurify`) | failed |
| Secret scan (`detect-secrets`, regex) | fixtures and placeholders only | passed |
| n8n workflow | not executed | skipped (no n8n, no credentials, by design) |
| Docker build | not run | skipped |
| Live LLM / job API calls | none | skipped (no credentials configured; not in scope) |

`docs/PROGRESS.md` reports a Windows baseline of 9 failed / 7 errors in upstream Windows-specific tests; that was not re-checked here.

## 2. Principles

- A test must fail when its target breaks (upstream's "anti-theater" rule).
- Default suites make no network or LLM calls. Live checks are opt-in, marked, and record date, source, status and counts.
- Synthetic fixtures live under `tests/fixtures/` or `app/skillbridge/data/samples/` and are named as synthetic.
  Real-data validation runs locally; only aggregate metrics are committed.
- Never fabricate vacancies. Never submit an application in a test: external actions use a simulated tool that records calls.

## 3. Test plan by milestone

| Area | Tests | Milestone |
|---|---|---|
| Agent contracts | input/output models reject bad data; scope filter drops contact data | B |
| Workflow | `daily_scan` graph on fake adapters; partial-failure run; cancellation | B |
| Checkpoint recovery | kill process mid-run, restart, run resumes, no duplicate ToolExecution | B |
| Scheduler | two app instances, one fires; misfire after sleep runs once | B |
| Policy | approval hash mismatch, expired approval, denied destination, budget stop | B |
| Adapters | recorded responses per source; pagination; 429 with Retry-After; schema drift | C |
| Dedup & verification | labelled duplicate pairs; scam-pattern fixtures | C |
| Ranking regression | NDCG/MRR/P@K must not drop more than 0.02 from baseline | C, D |
| Resume parsing | field-level accuracy on synthetic PDFs/DOCX | D |
| Tailoring facts | any new number/date/employer/skill not in evidence fails | D |
| Duplicate application | same posting + resume twice → blocked | E |
| Email classification | labelled synthetic emails | E |
| Prompt injection | Promptfoo suites over JDs, emails, pages, resumes | H |
| Privacy | contact data never in LLM payload logs; export/delete round trip | B, E |
| UI accessibility | keyboard paths, reduced motion, contrast (axe in vitest) | G |
| Dependencies & secrets | `pip-audit`, `npm audit`, `detect-secrets` before push | A, H |

## 4. How to run

```bash
cd apps/backend && uv sync --extra dev && uv run pytest
uv run python -m app.skillbridge.evaluate
cd ../frontend && npm ci && npx tsc --noEmit && npm run lint && npx vitest run
```
