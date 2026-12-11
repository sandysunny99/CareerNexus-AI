# Threat model (CareerNexus, 2026-12-11)

Scope: the local single-user app (FastAPI on loopback, Next.js, SQLite) with the Phase 2 NexusFlow and Job Radar code.
The wider privacy design is in [../architecture/SECURITY_AND_PRIVACY.md](../architecture/SECURITY_AND_PRIVACY.md).

## Assets

The candidate profile and resumes; application records and approvals; provider API keys (encrypted at rest by the
upstream code); the user's trust that nothing is sent or submitted without approval.

## Threats and controls

| # | Threat | Control in place | Status |
|---|---|---|---|
| T1 | Another device on the network reaches the API | Binds `127.0.0.1`; host-guard middleware; CORS limited to the frontend origin | In place (upstream) |
| T2 | A job posting carries prompt-injection text | Core mode sends nothing to a model. Resume lines come only from the profile, and the validator rejects any unmapped line, so posting text cannot reach the resume. SkillBridge flags injection patterns | In place |
| T3 | Fabricated experience, numbers or skills in a resume | Claim-to-evidence map; validator blocks new numbers, dates, skills, placeholders and unmapped lines | In place, tested |
| T4 | An approval reused for a different job, destination or resume | Approval bound to a payload hash; decision must echo it; single use; 3-day expiry | In place, tested |
| T5 | A crash repeats an external action (double submission) | Tool ledger commits STARTED first; restart marks UNKNOWN and blocks | In place, tested (no external action exists yet) |
| T6 | An application marked submitted without proof | SUBMITTED needs a confirmation reference; SUBMITTING/APPROVED can't be set by hand | In place, tested |
| T7 | Scam postings | Verification rejects pay-to-apply, unusual payment, chat-app-only contact, plain http | Pattern-based; will miss new patterns |
| T8 | SSRF through user-supplied board names | Board names are restricted to `[A-Za-z0-9._-]`; hosts are fixed per provider; redirects are not followed | In place, tested |
| T9 | Hammering job boards / breaking terms | One request per board per run, a per-run request budget, schedules at most hourly, documented public APIs only, no scraping, no login, no CAPTCHA handling | In place |
| T10 | Personal data committed to the public repo | `.gitignore` covers data folders, `jobs/`, resumes; CI secret scan with a reviewed baseline; synthetic fixtures only | In place |
| T11 | Malicious or vulnerable dependencies | Hash-locked install with `pip check`; 3-day release cooldown; pip-audit and npm audit in CI; licence allowlist; SBOMs | In place |
| T12 | Two processes run the same run or schedule | Run leases and a scheduler lease in SQLite | In place, tested |
| T13 | Profile data sent to a new model provider | Core mode makes no model calls; AI features use only the provider the user configured | In place |
| T14 | Stored job descriptions rendered as HTML in the UI (XSS) | Descriptions are stored as plain text; the frontend uses DOMPurify (patched) | API returns text; no UI yet |

## Known gaps

No authentication (single-user, loopback only: exposing the API on a LAN needs auth first). A timed-out task thread
keeps running until its own I/O timeout. Scam detection is a pattern list. Two application stores until the Kanban moves (ISSUE-17).
