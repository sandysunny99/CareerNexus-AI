# Legacy n8n workflow (reference only)

`job-search-agent.n8n.json` is the original n8n job-search workflow. It is kept **only as a migration reference**
for the native Python orchestration planned in
[`docs/architecture/N8N_MIGRATION_PLAN.md`](../../docs/architecture/N8N_MIGRATION_PLAN.md).

| Fact | Status (checked 2026-12-11) |
|---|---|
| Runtime requirement | **None.** CareerNexus AI does not need n8n to run. |
| Configured | **No.** Every credential slot is empty (`"id": ""`), the resume, Adzuna app id and Google Sheet id are `PASTE_...` placeholders, and `active` is `false`. |
| Tested | **No.** It has never been run from this repository. |
| Origin | A community template credited in its sticky note to "@canwe.ai" (canwe-guides.vercel.app/hired/). No licence file came with it. |

## Licence caveat

The template carries no licence. It is published here as a reference for the owner's own migration, not as
Apache-2.0 code of this project. If the original author objects, or if a licence cannot be confirmed, delete this
file: the migration plan documents every node, so nothing depends on it. See `docs/audit/ISSUES_AND_FIXES.md` (ISSUE-05).

## Do not

- Put API keys, a real resume or a real Sheet id in this file. Credentials belong in n8n's credential store, or,
  for CareerNexus, in `apps/backend/.env` (git-ignored).
- Re-enable it alongside the Python scheduler once that lands: two schedulers would score and draft the same jobs twice.
