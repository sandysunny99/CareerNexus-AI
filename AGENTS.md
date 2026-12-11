# AGENTS.md

Instructions for AI coding agents (Claude Code, Codex, Cursor, GitHub Copilot, Antigravity and others) opened in this repository.

## CareerNexus AI rules (read first)

This repository is **CareerNexus AI**, built on SkillBridge ATS and Resume Matcher. Plans and status live in
`docs/audit/`, `docs/architecture/` and `docs/roadmap/`. When changing code:

- The repository is **public**. Never commit resumes, cover letters, application records, `apps/backend/data/**`,
  `jobs/*`, `.env` files, tokens or cookies. Use synthetic fixtures only.
- Never submit a real job application, send an email or message, or call a portal on the user's behalf from code,
  tests or scripts. External actions go through the approval design in `docs/architecture/SECURITY_AND_PRIVACY.md`.
- Never invent experience, dates, employers, certifications or numbers in resume output.
- Keep deterministic SkillBridge scoring as the default; LLM steps are optional and budgeted.
- Don't claim a feature works unless a test or run shows it; update `docs/audit/IMPLEMENTATION_STATUS.md` when status changes.
- Do not scrape sites whose terms forbid it, and do not automate logins or CAPTCHAs.

## Using Resume Matcher

If the user wants to **use** Resume Matcher (set it up, create a master resume, tailor it to job descriptions, write a cover letter or outreach message, export a PDF), read and follow [`.claude/skills/resume-matcher/SKILL.md`](.claude/skills/resume-matcher/SKILL.md).

You do the AI work, so no API key is needed. The `resume-matcher` command stores, checks and renders what you write, and the user edits the result in the web app at <http://localhost:3000>. In Claude Code the same instructions are the `/resume-matcher` skill.

Job descriptions the user saves for you go in [`jobs/`](jobs/README.md). That folder and the app's `apps/backend/data/` hold personal data and are gitignored: never commit them.

## Changing Resume Matcher's code

If the user wants to **change** Resume Matcher itself, follow [`.claude/CLAUDE.md`](.claude/CLAUDE.md) and [CONTRIBUTING.md](.github/CONTRIBUTING.md). Setup for development is in [SETUP.md](SETUP.md).
