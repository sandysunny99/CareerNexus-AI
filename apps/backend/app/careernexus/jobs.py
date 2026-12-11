"""Normalise, verify and de-duplicate job postings, then store them.

Identity is exact: the same (provider, source id) or the same canonical URL is
the same job. Text similarity only *flags* a possible duplicate; it never
merges or drops a posting.
"""

import hashlib
import re
import uuid
from datetime import datetime, timedelta
from difflib import SequenceMatcher
from typing import Any
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from sqlalchemy import false, or_, select
from sqlalchemy.orm import Session

from app.careernexus.job_sources import RawJob
from app.careernexus.models import JobPosting, utcnow

# Query parameters that identify a job and must survive canonicalisation.
_KEEP_PARAMS = {"gh_jid", "jobid", "job_id", "id"}
PROVIDER_HOSTS = {
    "greenhouse": ("greenhouse.io",),
    "lever": ("lever.co",),
    "ashby": ("ashbyhq.com",),
}
MAX_AGE_DAYS = 60
INFO_PREFIX = "Info: "
MIN_DESCRIPTION = 200
SIMILARITY_FLAG = 0.92
_SCAM_PATTERNS = [
    (r"\b(pay|send)\b.{0,40}\b(fee|deposit|payment)\b", "asks the applicant to pay"),
    (r"\b(wire transfer|western union|gift ?cards?|crypto(currency)? payment)\b", "unusual payment method"),
    (r"\b(telegram|whatsapp)\b.{0,40}\b(interview|contact|apply)\b", "interview or contact only over chat apps"),
    (r"\bno (interview|experience) (needed|required)\b.{0,80}\$\s?\d", "no interview with pay promise"),
    (r"\b(bank account|ssn|social security number|passport (number|copy))\b.{0,40}\b(before|to apply|upfront)\b",
     "asks for sensitive documents before hiring"),
]  # fmt: skip


def canonical_url(url: str | None) -> str | None:
    """Lower-case scheme and host, drop fragments, tracking params and trailing '/'."""
    if not url:
        return None
    parts = urlsplit(url.strip())
    if not parts.scheme or not parts.netloc:
        return None
    query = [(k, v) for k, v in parse_qsl(parts.query) if k.lower() in _KEEP_PARAMS]
    path = re.sub(r"/+$", "", parts.path) or "/"
    return urlunsplit(
        (parts.scheme.lower(), parts.netloc.lower(), path, urlencode(sorted(query)), "")
    )


def normalise_text(text: str) -> str:
    return re.sub(r"\s+", " ", text or "").strip().lower()


def content_hash(company: str, title: str, description: str) -> str:
    basis = "|".join(normalise_text(x) for x in (company, title, description))
    return hashlib.sha256(basis.encode("utf-8")).hexdigest()


def verify(job: RawJob, now: datetime | None = None) -> tuple[str, list[str]]:
    """Return (verified | flagged | rejected | user_provided, notes).

    ``verified`` means: the record came from the employer's own board API, the
    link is https, it has a title and a full description, and it shows none of
    the scam signs below. Age is only noted for board postings, because a board
    lists open roles only. It does not mean the role is still open
    beyond what the board itself reported at fetch time.
    """
    now = now or utcnow()
    notes: list[str] = []
    hard = False
    if not job.title:
        notes.append("Missing title.")
        hard = True
    if not job.description.strip():
        notes.append("Missing description.")
        hard = True
    elif len(job.description) < MIN_DESCRIPTION:
        notes.append(f"Short description (under {MIN_DESCRIPTION} characters).")
    url = job.apply_url or job.url
    if url:
        parts = urlsplit(url)
        if parts.scheme != "https":
            notes.append("Link is not https.")
            hard = True
        hosts = PROVIDER_HOSTS.get(job.provider)
        host = (parts.hostname or "").lower()
        if hosts and not any(host == h or host.endswith("." + h) for h in hosts):
            notes.append(f"Apply link is on {host}, the employer's own site.")
    elif job.provider != "manual":
        notes.append("No link to the posting.")
    if job.posted_at and now - job.posted_at > timedelta(days=MAX_AGE_DAYS):
        # A board API lists only open roles, so age alone is information, not a
        # flag: big employers keep evergreen roles open for months (live check,
        # 2026-12-11). Postings from anywhere else are flagged when old.
        if job.provider in PROVIDER_HOSTS:
            notes.append(f"{INFO_PREFIX}Listed for more than {MAX_AGE_DAYS} days.")
        else:
            notes.append(f"Posted more than {MAX_AGE_DAYS} days ago; it may be closed.")
    text = f"{job.title}\n{job.description}"
    for pattern, label in _SCAM_PATTERNS:
        if re.search(pattern, text, re.IGNORECASE | re.DOTALL):
            notes.append(f"Possible scam sign: {label}.")
            hard = True
    if hard:
        return "rejected", notes
    if job.provider == "manual":
        return "user_provided", notes
    soft = [
        n
        for n in notes
        if not (n.startswith("Apply link is on") or n.startswith(INFO_PREFIX))
    ]
    return ("flagged" if soft else "verified"), notes


def _find_similar(session: Session, job: RawJob, exclude_id: str | None) -> str | None:
    stmt = select(JobPosting.id, JobPosting.title, JobPosting.description).where(
        JobPosting.company == job.company
    )
    target = normalise_text(f"{job.title} {job.description[:2000]}")
    for jid, title, desc in session.execute(stmt):
        if jid == exclude_id:
            continue
        other = normalise_text(f"{title} {desc[:2000]}")
        if SequenceMatcher(None, target, other).ratio() >= SIMILARITY_FLAG:
            return jid
    return None


def upsert(session: Session, job: RawJob, origin: str) -> tuple[JobPosting, str]:
    """Store or update one posting. Returns (posting, created|updated|duplicate_url)."""
    url = canonical_url(job.url or job.apply_url)
    chash = content_hash(job.company, job.title, job.description)
    status, notes = verify(job)
    existing = session.scalar(
        select(JobPosting).where(
            or_(
                (JobPosting.provider == job.provider)
                & (JobPosting.source_job_id == job.source_job_id),
                (JobPosting.canonical_url == url) if url else false(),
            )
        )
    )
    if existing is not None:
        outcome = (
            "updated"
            if (existing.provider, existing.source_job_id)
            == (job.provider, job.source_job_id)
            else "duplicate_url"
        )
        if outcome == "updated":
            existing.title = job.title
            existing.description = job.description
            existing.location = job.location
            existing.remote = job.remote
            existing.apply_url = job.apply_url
            existing.posted_at = job.posted_at
            existing.content_hash = chash
            existing.verification = status
            existing.verification_notes = notes
            existing.fetched_at = utcnow()
        return existing, outcome
    posting = JobPosting(
        id=uuid.uuid4().hex,
        provider=job.provider,
        source_job_id=job.source_job_id,
        origin=origin,
        canonical_url=url,
        apply_url=job.apply_url,
        company=job.company,
        title=job.title,
        location=job.location,
        remote=job.remote,
        description=job.description,
        posted_at=job.posted_at,
        content_hash=chash,
        verification=status,
        verification_notes=notes,
    )
    same_content = session.scalar(
        select(JobPosting.id).where(JobPosting.content_hash == chash)
    )
    posting.possible_duplicate_of = same_content or _find_similar(session, job, None)
    session.add(posting)
    session.flush()
    return posting, "created"


def manual_job(
    company: str,
    title: str,
    description: str,
    url: str | None = None,
    location: str = "",
) -> RawJob:
    """A posting the user pasted. Its id is a hash of its content."""
    source_id = content_hash(company, title, description)[:16]
    return RawJob(
        provider="manual",
        source_job_id=source_id,
        company=company.strip(),
        title=title.strip(),
        url=url,
        apply_url=url,
        location=location,
        remote="unknown",
        description=description.strip(),
        posted_at=None,
    )


def posting_dict(p: JobPosting, full: bool = False) -> dict[str, Any]:
    out: dict[str, Any] = {
        "id": p.id,
        "provider": p.provider,
        "source_job_id": p.source_job_id,
        "origin": p.origin,
        "company": p.company,
        "title": p.title,
        "location": p.location,
        "remote": p.remote,
        "url": p.canonical_url,
        "apply_url": p.apply_url,
        "posted_at": p.posted_at.isoformat() if p.posted_at else None,
        "fetched_at": p.fetched_at.isoformat(),
        "verification": p.verification,
        "verification_notes": p.verification_notes,
        "possible_duplicate_of": p.possible_duplicate_of,
    }
    if full:
        out["description"] = p.description
    return out
