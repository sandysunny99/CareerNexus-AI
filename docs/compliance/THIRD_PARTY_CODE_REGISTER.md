# Third-party code register

Every piece of code in this repository that did not originate here. Ideas-only references are listed separately.

| Component | Source | Commit / version | Licence | Location | Changes |
|---|---|---|---|---|---|
| Resume Matcher (base application) | github.com/srbhr/Resume-Matcher | `950b700b3cc84ba8543e954d4212d7c375b09a27` | Apache-2.0 | whole repo except the paths below | modified files listed in `THIRD_PARTY_NOTICES.md` |
| n8n job-search template | community template credited to "@canwe.ai" | — | **none provided** | `workflows/legacy/job-search-agent.n8n.json` | reference only; not offered under Apache-2.0; deletable |

Original CareerNexus / SkillBridge code (Apache-2.0): `apps/backend/app/skillbridge/**`, `apps/backend/app/careernexus/**`,
`apps/backend/app/routers/skillbridge.py`, `apps/backend/app/routers/careernexus.py`, `apps/frontend/app/(skillbridge)/**`,
`apps/frontend/components/skillbridge/**`, `apps/frontend/lib/api/skillbridge.ts`, `scripts/check_licenses.py`,
`apps/backend/tests/unit/test_careernexus.py`, `apps/backend/tests/integration/test_careernexus_api.py`,
`apps/backend/tests/careernexus_helpers.py` and the synthetic fixtures in `apps/backend/tests/fixtures/careernexus/`.
The fixture JSON follows the public response shapes of the Greenhouse, Lever and Ashby job-board APIs; it contains no
copied listings.

## Ideas only (no code copied)

See `THIRD_PARTY_NOTICES.md` ("Ideas only") and `docs/research/OPEN_SOURCE_RESEARCH.md`. NexusFlow's supervisor/state
design follows publicly documented LangGraph concepts (MIT); no LangGraph code is vendored.
