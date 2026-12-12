# Issues and fixes

Found 2026-12-11. Severity: **High** (breaks something or exposes risk now), **Medium** (blocks the CareerNexus plan or
misleads), **Low** (hygiene). "Fixed here" means changed in branch `claude/careernexus-architecture-baseline`.

| ID | Severity | Title | Status |
|---|---|---|---|
| ISSUE-01 | High | Docker publish workflow runs on every push to `main` and targets the upstream image | Fixed here (owner approved 2026-12-11) |
| ISSUE-02 | Medium | `docker-compose.yml` names the upstream image | Fixed in Phase 2 (`ghcr.io/sandysunny99/careernexus-ai`) |
| ISSUE-03 | High | `filelock 4.2.1` has 30 published advisories | Fixed in Phase 2 (filelock 4.3.3 with litellm 1.109.1; pip-audit clean) |
| ISSUE-04 | High | `dompurify ≤ 3.4.18` (frontend) has a high advisory | Fixed in Phase 2 (dompurify 3.5.1; npm audit clean) |
| ISSUE-05 | Medium | n8n template has no licence and is in a public Apache-2.0 repo | Partly fixed here |
| ISSUE-06 | Medium | Two application trackers with different stores | Fixed: the SkillBridge tracker uses the shared store; the Kanban keeps its table, and each screen lists the other's records read-only (DECISIONS #33) |
| ISSUE-07 | Medium | SkillBridge JSON writes are not atomic and not locked | Partly fixed: the tracker is in SQLite now; profile memory files are still plain writes |
| ISSUE-08 | Medium | Fork is 248 commits behind upstream Resume Matcher | Open |
| ISSUE-09 | Medium | n8n workflow design flaws (see below) | Documented; superseded by migration plan |
| ISSUE-10 | Low | `.claude/CLAUDE.md` links to `docs/agent/` and `docs/portable/`, which are git-ignored and absent | Open |
| ISSUE-11 | Low | Upstream community files point to the upstream maintainer | Open |
| ISSUE-12 | Low | `uv.lock` is git-ignored | Open |
| ISSUE-13 | Low | Squashed import lost upstream and SkillBridge history | Accepted; documented |
| ISSUE-14 | Low | README described two tools, not one platform | Fixed here |
| ISSUE-15 | High | Docker build failed at `pip check`: litellm 1.108.0 needs `filelock<4`, the lock pinned 4.2.1 | Fixed in Phase 2 (litellm 1.109.1 allows `filelock<5`; hashes and `pip check` kept) |
| ISSUE-16 | Medium | No CI on pull requests | Fixed in Phase 2 (`.github/workflows/ci.yml`) |
| ISSUE-17 | Medium | A third application store: NexusFlow keeps pipeline applications in `careernexus.db` | Fixed as one view: SkillBridge and NexusFlow share `cn_applications`; the upstream Kanban keeps its table (owner's choice) and both lists show on `/agents` and `/tracker` |
| ISSUE-18 | Medium | A backend CI run hung for 5 hours in the upstream `test_pdf_lifecycle.py` (real Chrome render), and the same run had 2 failures in the timing-sensitive `test_parse_deadline_marks_only_owned_processing_attempt_failed`. Locally it hung once in about 70 runs and the failures did not come back | Mitigated: every CI job has a 30-minute limit, and a test that runs over 5 minutes prints all thread stacks and ends the run. Root cause still open: the next hang's stack dump will show the call |
| ISSUE-19 | Low | The upstream resume-wizard test `protects updated wizard state when its local backup fails` failed about 1 run in 15: the reload guard was attached in a passive effect, so for a moment the "draft not saved" warning showed without the guard | Fixed: the guard is attached in a layout effect, in the same commit as the warning (0 failures in 30 runs) |
| ISSUE-20 | Medium | CI on `main` failed the licence check: `uv sync` resolved fresh (no `uv.lock` in Git) and installed flatbuffers 26.12.11, published the day before, whose metadata says `Apache 2.0` instead of the SPDX `Apache-2.0` | Fixed: the check maps a few unambiguous one-line spellings to SPDX (`Apache 2.0` to `Apache-2.0`; `3-Clause BSD License`, used by protobuf 7.36.2 from the lockfile, to `BSD-3-Clause`); anything else is still reported, and the backend CI job installs with the same 3-day cooldown as `requirements-lock.txt` (`UV_EXCLUDE_NEWER`) |
| ISSUE-21 | Medium | An upload whose time limit ran out right after its resume row was saved, but before the row was claimed, left the resume stuck in "processing" with no owner. Seen on a slow CI runner as a failure of the upstream `test_deadline_during_claim_retires_committed_owner_before_returning` | Fixed: the insert is shielded, and a cancelled upload marks its own unclaimed row failed. New deterministic test `test_deadline_after_insert_before_claim_retires_the_new_row` (failed before the fix) |

---

### ISSUE-01 · Docker publish on every push (High)
- **File:** `.github/workflows/docker-publish.yml`
- **Evidence:** Actions run 48737094303 (push to `main`, 2026-12-11) failed at *Build and push*. The `images:` list is
  `ghcr.io/srbhr/resume-matcher`, which this repository cannot write to.
- **Root cause:** inherited upstream release workflow; triggers on `push: main` and `v*.*.*` tags.
- **Fix (applied in this branch after the owner approved it):** make it
  `workflow_dispatch` only, default `dry_run: true`, and set `images:` to `ghcr.io/sandysunny99/careernexus-ai`. Or delete it
  until a release is wanted. Every push to `main` until then produces a failed run and burns Actions minutes.
- **Validate:** push to `main` creates no run; a manual dry run builds both architectures.

### ISSUE-02 · Compose uses the upstream image name
- **File:** `docker-compose.yml` (`image: ghcr.io/srbhr/resume-matcher`, `container_name: resume-matcher`)
- **Risk:** `docker compose pull` fetches upstream Resume Matcher, which has no SkillBridge code.
- **Fix:** rename the image and container to `careernexus-ai`, or drop `image:` so Compose always builds locally.
- **Validate:** `docker compose config` shows the new name; `docker compose up --build` serves `/skillbridge`.

### ISSUE-03 · `filelock` advisories
- **Evidence:** `pip-audit -r apps/backend/requirements-lock.txt` → 30 advisories, all `filelock 4.2.1`, fixed in `4.3.0`.
- **Root cause:** lock taken from upstream at the fork point.
- **Fix:** bump `filelock` in `requirements-lock.txt` (hash-pinned) and re-run `tests/unit/test_requirements_lock.py`, or rebase on upstream (ISSUE-08).
- **Validate:** `pip-audit` clean; backend suite green.

### ISSUE-04 · `dompurify` advisory
- **Evidence:** `npm audit` → 1 high, `dompurify ≤ 3.4.18`, fix available.
- **Fix:** `npm update dompurify` (or `npm audit fix`), commit `package-lock.json`.
- **Validate:** `npm audit` 0 high; vitest and `tsc` green.

### ISSUE-05 · n8n template licence
- **File:** `workflows/legacy/job-search-agent.n8n.json`
- **Evidence:** sticky note credits "@canwe.ai"; no licence file or header.
- **Fix here:** moved to `workflows/legacy/`, README states it is a reference only, not Apache-2.0 project code, and
  that it can be deleted with no loss because `N8N_MIGRATION_PLAN.md` documents every node.
- **Owner decision:** keep it (reference) or delete it from the public repo. Deleting it would not remove it from `main`'s history.

### ISSUE-06 · Two trackers
- **Files:** `app/routers/applications.py` (SQLite, Kanban) and `app/skillbridge/applications.py` (JSON).
- **Fix:** one `Application` + `ApplicationEvent` model in SQLite (`DATA_MODEL.md`), an import from the JSON file,
  and the SkillBridge endpoints kept as a thin compatibility layer for one release.

### ISSUE-07 · Non-atomic file writes
- **Files:** `app/skillbridge/applications.py:48`, `app/skillbridge/profile_memory.py:162` use `Path.write_text`.
- **Risk:** a crash mid-write truncates the tracker or a profile entry; two requests can overwrite each other.
- **Fix:** write to a temp file and `os.replace`, behind a process lock; longer term move to SQLite.
- **Validate:** a test that kills a write mid-way and checks the old file survives.

### ISSUE-08 · Upstream drift
- **Evidence:** `git log 950b700b..0398de18` on `srbhr/Resume-Matcher` = 248 commits, including tailoring, upload and LLM fixes.
- **Fix:** add `upstream` as a remote and merge on a branch; the modified-file list in `THIRD_PARTY_NOTICES.md` is the
  conflict map. Do it before Milestone D (resume intelligence), not now.

### ISSUE-09 · n8n workflow design flaws
Read from the JSON; none of this was executed.
1. Search terms are fixed (`what=fresher`, `where=India`). The owner is not a fresher; preferences should come from the profile.
2. Job descriptions are cut to 500 characters before scoring and tailoring.
3. One LLM call scores up to 50 jobs at once and the reply is parsed by slicing between the first `{` and last `}`; a malformed reply drops the run.
4. "Make the sheet row" joins three node outputs by array index; if any call fails or filters, resumes and messages attach to the wrong job.
5. Dedup is per batch only (title + company); the same job is re-scored every day it stays in the 24-hour window.
6. The whole resume is sent to the LLM for every step with no redaction or budget.
7. "Lessons" are free text in n8n static data and fed back into the scoring prompt: an unreviewed feedback loop that can drift.
8. No approval, audit trail, retry policy or cost accounting.

### ISSUE-10 · Dead links for agents
- `.claude/CLAUDE.md` tells agents to read `docs/agent/README.md` and the Swiss design pack under `docs/portable/`;
  both are ignored by `.gitignore` (`/docs/agent/`, `/docs/portable/`) and not present.
- **Fix:** either vendor the needed parts of upstream's agent docs or rewrite `.claude/CLAUDE.md` for CareerNexus.

### ISSUE-11 · Upstream community files
- `.github/FUNDING.yml` (sponsors button for the upstream author), `.github/SECURITY.md` ("contact a maintainer" of
  Resume-Matcher), `.github/CODE_OF_CONDUCT.md` (upstream author's email).
- **Fix:** replace with CareerNexus contacts or remove `FUNDING.yml`. Left unchanged here because it is the owner's call.

### ISSUE-12 · `uv.lock` ignored
- `requirements-lock.txt` is the pinned set used by Docker, but local `uv sync` resolves fresh. Decide on one: commit
  `uv.lock`, or document `uv pip sync requirements-lock.txt` for local installs.

### ISSUE-13 · History
- The public repo has one squashed commit. Upstream authorship lives in `THIRD_PARTY_NOTICES.md` and
  `docs/UPSTREAM_README.md`. Rewriting `main` to restore history would need a force-push; not recommended.

### ISSUE-14 · README
- Fixed here: the README now opens with CareerNexus, a status table and links to the audit; the SkillBridge content follows unchanged.
