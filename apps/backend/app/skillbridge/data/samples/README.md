# Sample datasets (synthetic)

All people, companies and numbers here are made up. No real personal data.

- `jds/*.txt`: 7 job descriptions across roles and seniority levels (one with language, work-permit and on-site conditions).
- `resumes/*.txt`: 10 resumes, including a keyword-stuffed one that also contains prompt-injection text.
- `labels.csv`: graded relevance per (jd, resume): 2 = strong, 1 = maybe. Pairs not listed count as 0 = no.
- `profile_demo.json`: a demo profile (preferences + three applications) for the Profile and Applications screens.

A custom dataset uses the same layout (plus an optional `taxonomy.json`). Put it in
`apps/backend/data/skillbridge/` (git-ignored) or the folder set by `SKILLBRIDGE_DATA_DIR`.
