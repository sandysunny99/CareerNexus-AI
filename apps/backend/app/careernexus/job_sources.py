"""Job Radar adapters for public job-board APIs that employers publish.

Only documented, unauthenticated read endpoints are called, one request per
board, with a timeout and an identifying User-Agent. There is no scraping, no
login and no CAPTCHA handling. Each adapter returns ``RawJob`` records with the
full description kept as plain text.

- Greenhouse Job Board API: GET boards-api.greenhouse.io/v1/boards/{board}/jobs?content=true
- Lever Postings API:      GET api.lever.co/v0/postings/{site}?mode=json (EU: api.eu.lever.co)
- Ashby Job Posting API:   GET api.ashbyhq.com/posting-api/job-board/{board}
"""

import html
import re
from dataclasses import dataclass, field
from datetime import UTC, datetime
from html.parser import HTMLParser
from typing import Any

import httpx

USER_AGENT = "CareerNexusAI/0.1 (+https://github.com/sandysunny99/CareerNexus-AI)"
TIMEOUT = httpx.Timeout(20.0, connect=10.0)
PROVIDERS = ("greenhouse", "lever", "ashby")
_BOARD_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,99}$")


class SourceError(RuntimeError):
    """The board could not be read (network, HTTP status or unexpected shape)."""


@dataclass
class RawJob:
    provider: str
    source_job_id: str
    company: str
    title: str
    url: str | None
    apply_url: str | None
    location: str
    remote: str  # yes | no | unknown
    description: str
    posted_at: datetime | None
    extra: dict[str, Any] = field(default_factory=dict)


class _TextExtractor(HTMLParser):
    _BLOCK = {"p", "div", "br", "li", "ul", "ol", "h1", "h2", "h3", "h4", "tr"}

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in self._BLOCK:
            self.parts.append("\n")
        if tag == "li":
            self.parts.append("- ")

    def handle_endtag(self, tag: str) -> None:
        if tag in self._BLOCK:
            self.parts.append("\n")

    def handle_data(self, data: str) -> None:
        self.parts.append(data)


def html_to_text(markup: str) -> str:
    """Plain text from job-board HTML; keeps list items and paragraphs."""
    parser = _TextExtractor()
    parser.feed(markup or "")
    parser.close()
    text = "".join(parser.parts).replace("\xa0", " ")
    lines = [re.sub(r"[ \t]+", " ", ln).strip() for ln in text.splitlines()]
    out: list[str] = []
    for ln in lines:
        if ln or (out and out[-1]):
            out.append(ln)
    return "\n".join(out).strip()


def _dt(value: Any) -> datetime | None:
    if value in (None, ""):
        return None
    try:
        if isinstance(value, (int, float)):  # Lever: epoch milliseconds
            return datetime.fromtimestamp(value / 1000, UTC).replace(tzinfo=None)
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        if parsed.tzinfo is not None:
            parsed = parsed.astimezone(UTC).replace(tzinfo=None)
        return parsed
    except (ValueError, OSError, OverflowError):
        return None


def _remote_flag(*hints: Any) -> str:
    text = " ".join(str(h) for h in hints if h).lower()
    if not text:
        return "unknown"
    if "remote" in text and not re.search(r"\b(on-?site|hybrid)\b", text):
        return "yes"
    if re.search(r"\b(on-?site|hybrid|in[- ]office)\b", text):
        return "no"
    return "unknown"


def check_board(board: str) -> str:
    if not _BOARD_RE.match(board or ""):
        raise ValueError("Board names are letters, digits, '.', '_' or '-'.")
    return board


def board_url(provider: str, board: str, region: str = "global") -> str:
    board = check_board(board)
    if provider == "greenhouse":
        return f"https://boards-api.greenhouse.io/v1/boards/{board}/jobs?content=true"
    if provider == "lever":
        host = "api.eu.lever.co" if region == "eu" else "api.lever.co"
        return f"https://{host}/v0/postings/{board}?mode=json"
    if provider == "ashby":
        return f"https://api.ashbyhq.com/posting-api/job-board/{board}?includeCompensation=false"
    raise ValueError(
        f"Unknown provider '{provider}'. Use one of {', '.join(PROVIDERS)}."
    )


def parse_greenhouse(payload: Any, company: str) -> list[RawJob]:
    if not isinstance(payload, dict) or not isinstance(payload.get("jobs"), list):
        raise SourceError("Greenhouse response has no 'jobs' list.")
    jobs: list[RawJob] = []
    for item in payload["jobs"]:
        content = html.unescape(item.get("content") or "")  # entity-encoded HTML
        location = (item.get("location") or {}).get("name") or ""
        jobs.append(
            RawJob(
                provider="greenhouse",
                source_job_id=str(item["id"]),
                company=item.get("company_name") or company,
                title=(item.get("title") or "").strip(),
                url=item.get("absolute_url"),
                apply_url=item.get("absolute_url"),
                location=location,
                remote=_remote_flag(location),
                description=html_to_text(content),
                posted_at=_dt(item.get("first_published") or item.get("updated_at")),
            )
        )
    return jobs


def parse_lever(payload: Any, company: str) -> list[RawJob]:
    if not isinstance(payload, list):
        raise SourceError("Lever response is not a list of postings.")
    jobs: list[RawJob] = []
    for item in payload:
        cats = item.get("categories") or {}
        sections = [
            item.get("descriptionPlain") or html_to_text(item.get("description") or "")
        ]
        for block in item.get("lists") or []:
            sections.append(block.get("text") or "")
            sections.append(html_to_text(block.get("content") or ""))
        sections.append(
            item.get("additionalPlain") or html_to_text(item.get("additional") or "")
        )
        location = cats.get("location") or ""
        jobs.append(
            RawJob(
                provider="lever",
                source_job_id=str(item["id"]),
                company=company,
                title=(item.get("text") or "").strip(),
                url=item.get("hostedUrl"),
                apply_url=item.get("applyUrl") or item.get("hostedUrl"),
                location=location,
                remote=_remote_flag(item.get("workplaceType"), location),
                description="\n\n".join(s.strip() for s in sections if s and s.strip()),
                posted_at=_dt(item.get("createdAt")),
                extra={"commitment": cats.get("commitment"), "team": cats.get("team")},
            )
        )
    return jobs


def parse_ashby(payload: Any, company: str) -> list[RawJob]:
    if not isinstance(payload, dict) or not isinstance(payload.get("jobs"), list):
        raise SourceError("Ashby response has no 'jobs' list.")
    jobs: list[RawJob] = []
    for item in payload["jobs"]:
        if item.get("isListed") is False:
            continue
        location = item.get("location") or ""
        remote = (
            "yes"
            if item.get("isRemote")
            else _remote_flag(item.get("workplaceType"), location)
        )
        jobs.append(
            RawJob(
                provider="ashby",
                source_job_id=str(item.get("id") or item.get("jobUrl")),
                company=company,
                title=(item.get("title") or "").strip(),
                url=item.get("jobUrl"),
                apply_url=item.get("applyUrl") or item.get("jobUrl"),
                location=location,
                remote=remote,
                description=item.get("descriptionPlain")
                or html_to_text(item.get("descriptionHtml") or ""),
                posted_at=_dt(item.get("publishedAt")),
                extra={"employment_type": item.get("employmentType")},
            )
        )
    return jobs


PARSERS = {"greenhouse": parse_greenhouse, "lever": parse_lever, "ashby": parse_ashby}


def fetch_board(
    client: httpx.Client,
    provider: str,
    board: str,
    company: str,
    region: str = "global",
) -> list[RawJob]:
    """One GET to the board's public API; raises ``SourceError`` on any failure."""
    url = board_url(provider, board, region)
    try:
        resp = client.get(
            url, headers={"User-Agent": USER_AGENT, "Accept": "application/json"}
        )
    except httpx.HTTPError as exc:
        raise SourceError(
            f"{provider}/{board}: request failed ({type(exc).__name__})."
        ) from exc
    if resp.status_code == 404:
        raise SourceError(f"{provider}/{board}: board not found (404).")
    if resp.status_code == 429:
        raise SourceError(f"{provider}/{board}: rate limited (429); try later.")
    if resp.status_code >= 400:
        raise SourceError(f"{provider}/{board}: HTTP {resp.status_code}.")
    try:
        payload = resp.json()
    except ValueError as exc:
        raise SourceError(f"{provider}/{board}: response is not JSON.") from exc
    return PARSERS[provider](payload, company)


def make_client() -> httpx.Client:
    return httpx.Client(timeout=TIMEOUT, follow_redirects=False)
