# Data provenance

| Data | Where | Origin | Licence / terms | Redistributable |
|---|---|---|---|---|
| Sample JDs, resumes, labels, demo profile | `apps/backend/app/skillbridge/data/samples/` | written for this project; all people and companies invented | Apache-2.0 | yes |
| Skill taxonomy (66 skills) | `apps/backend/app/skillbridge/data/taxonomy.json` | curated for this project | Apache-2.0 | yes |
| NexusFlow test fixtures (job-board responses) | `apps/backend/tests/fixtures/careernexus/` | synthetic, shaped like the public Greenhouse/Lever/Ashby responses; marked synthetic | Apache-2.0 | yes |
| Live job postings | runtime only, `apps/backend/data/careernexus/` (git-ignored) | Greenhouse, Lever, Ashby public job-board APIs | each employer's posting; used for the user's own search | **no** — never committed |
| User profile, resumes, applications | runtime only, git-ignored data folders | the user | private | **no** |
| O*NET, ESCO | not used | — | licences and attribution must be checked before import | — |

Rules: synthetic fixtures are named as synthetic and never shown as live results; live data stays on the user's machine.
