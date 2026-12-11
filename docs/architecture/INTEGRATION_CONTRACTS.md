# Integration contracts

Status: **design**. None of these integrations exist in code yet except the LLM providers.

## Job source adapter

```python
class JobSourceAdapter(Protocol):
    kind: str                               # "greenhouse", "lever", "ashby", "adzuna", "import"
    def configure(self, cfg: dict) -> None: ...
    async def search(self, q: SavedSearch, since: datetime | None) -> AsyncIterator[RawPosting]: ...
    async def fetch(self, external_id: str) -> RawPosting | None: ...   # for freshness checks
    def normalise(self, raw: RawPosting) -> JobPosting: ...
    async def health(self) -> SourceHealth: ...
```

Shared behaviour (in a base class, not per adapter): httpx client with timeouts, per-source rate limit (token bucket),
retry on 429/5xx with `Retry-After`, ETag/Last-Modified caching, response size cap, `retrieved_at` stamping, and a
recorded-fixture test per adapter.

| Adapter | Endpoint | Auth | Pagination | Notes |
|---|---|---|---|---|
| Greenhouse | `GET https://boards-api.greenhouse.io/v1/boards/{token}/jobs?content=true` | none | none (all jobs) | per-company token in `Company.ats_board` |
| Lever | `GET https://api.lever.co/v0/postings/{site}?mode=json` (EU host `api.eu.lever.co`) | none | `skip`/`limit` | read-only; never call the application POST |
| Ashby | `GET https://api.ashbyhq.com/posting-api/job-board/{board}` | none | none | `includeCompensation=true` optional |
| Adzuna | `GET https://api.adzuna.com/v1/api/jobs/{country}/search/{page}` | `app_id` + `app_key` | page | free key; country `in` for India |
| Import | paste / file / email alert | — | — | for LinkedIn, Naukri, Indeed, Foundit and others |

Restricted portals (LinkedIn, Naukri, Indeed, Foundit, Wellfound, Instahyre): **manual import only** unless a portal
offers a documented API to individuals. No scraping, no credential storage for those sites, no CAPTCHA handling.

## LLM gateway

Reuse upstream `app/llm.py` (LiteLLM) and SkillBridge `ai.py` provider detection. Add:

```python
async def complete(task: AgentTaskIn, messages, schema: type[BaseModel], tier: Literal["cheap", "strong"],
                   data_class: DataClass) -> tuple[BaseModel, ModelUsage]
```

- Chooses a model by `tier` and `data_class` (see SECURITY_AND_PRIVACY §4).
- Cache key `sha256(model, messages, schema)`; cache hit costs $0 and is recorded as such.
- Refuses when the run or day budget would be exceeded.
- Records tokens and cost per call (`ModelUsage`).

## Gmail (Milestone E)

- OAuth scope: `gmail.readonly` to classify replies; drafts only with `gmail.compose` if the user enables drafting.
  No `gmail.send` in the default build.
- Only messages under a user-chosen label or from job-related senders are read.
- Output: `ApplicationEvent` proposals; the user confirms ambiguous ones.

## Calendar (Milestone E)

- Read events to detect interviews; create prep reminders only after approval.

## Frontend ↔ backend

- REST under `/api/v1/` (existing prefix).
- New: `POST /runs`, `GET /runs/{id}`, `GET /runs/{id}/events` (Server-Sent Events: task status, costs, approvals),
  `GET/POST /approvals`, `GET /jobs`, `GET /matches`, `GET/POST /resume-versions`, `GET /audit`.
- SkillBridge endpoints under `/api/v1/skillbridge/*` stay for compatibility.
