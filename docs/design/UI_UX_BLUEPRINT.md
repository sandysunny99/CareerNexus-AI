# UI/UX blueprint

> **Status (2026-12-11):** the Agent Command Center is built at `/agents` in the SkillBridge route group and theme. It
> shows only API data (empty states when there is none). The run graph is a task list for now (no React Flow), since
> the workflow is linear. English only, like the other SkillBridge pages.

Status: **planning only**. Implementation is Milestone G, after the owner approves this blueprint.

## 1. Starting point (what exists)

- Next.js 16, React 19, Tailwind v4, `motion`, `lucide-react`, `@phosphor-icons/react`, `@dnd-kit` (Kanban), TipTap.
- SkillBridge has its own route group `app/(skillbridge)/` with light "paper" and dark "command centre" themes,
  hand-built SVG charts (`components/skillbridge/charts.tsx`: gauge, stacked bar, radar) and original 3D-style icons.
- Upstream Resume Matcher screens use the Swiss International Style, enforced by `scripts/swiss-guard.mjs`.
- No chart library dependency; no graph library.

Decision: **build CareerNexus on the SkillBridge route group and themes**, keep upstream screens reachable under
Resume Studio until they are restyled. Add only React Flow (MIT) for the agent graph. Keep hand-built SVG charts;
add ECharts only if a needed chart is impractical by hand.

## 2. Information architecture

```
CareerNexus
├── Career Overview        today's run, shortlist, approvals waiting, funnel, spend
├── Job Radar              saved searches, sources + health, postings table, posting detail
├── Resume Studio          master profile/evidence, versions, diff, PDF/DOCX export (upstream builder inside)
├── ATS Intelligence       score a resume, job fit, recruiter mode (SkillBridge screens)
├── Application Workspace  Kanban (9 statuses), application detail with timeline, package builder
├── Company Intelligence   company briefs with citations
├── Agent Command Center   runs, live graph, task timeline, approvals inbox, costs, controls
├── Career Growth          skill heatmap, demand, learning plan
├── Interview Lab          question sets, mock sessions, feedback
├── Activity & Audit       AuditEvent log, exports, delete-all
└── Settings               providers + per-step model tier, budgets, sources, privacy routing, schedule
```

## 3. Key screens (wireframes)

**Career Overview**
```
┌ Today ───────────────────────────────┬ Approvals (3) ────────────┐
│ Run 08:00 ✓ 47 found · 6 new · 2 dup │ ▸ Outreach · Acme · SOC L2 │
│ Shortlist                            │ ▸ Resume v4 · Beta Corp     │
│  92  Detection Eng · Acme  [Prepare] │ ▸ Follow-up · Gamma         │
│  88  Cloud Sec · Beta      [Prepare] ├ Spend this week ───────────┤
│  …                                    │ $0.31 / $1.50  ▓▓░░░░░    │
├ Funnel (real data only) ─────────────┴────────────────────────────┤
│ Saved 40 → Applied 12 → Replied 3 → Interview 1                    │
└────────────────────────────────────────────────────────────────────┘
```

**Agent Command Center**
```
┌ Runs ───────────┬ Graph (React Flow) ─────────────────────────────┐
│ ● daily_scan    │ Supervisor → Discovery ✓ → Verify ✓ → Match ◐   │
│   08:00 running │                     ↘ Research ○ → Outreach ○    │
│ ✓ manual 07:41  ├ Timeline (SSE) ──────────────────────────────────┤
│ ✗ daily 12-10   │ 08:00:02 discovery greenhouse 23 jobs            │
│                 │ 08:00:05 verification 2 duplicates, 1 expired     │
│ [Pause][Cancel] │ 08:00:09 match rubric 5 jobs  $0.006             │
└─────────────────┴──────────────────────────────────────────────────┘
```

**Resume Studio – version diff**: two columns, changed bullets highlighted; each change has a chip "why" →
opens the evidence line it relies on; unsupported changes cannot be saved.

**Approval inbox**: each card shows action, destination, exact payload, the hash's short id, evidence links,
[Approve] [Edit] [Reject]. Editing creates a new request (old one shows "superseded").

## 4. Visual system

- Keep the two existing SkillBridge themes as the base tokens; formalise them as CSS variables
  (`--cn-bg`, `--cn-surface`, `--cn-ink`, `--cn-muted`, `--cn-accent`, `--cn-success`, `--cn-warning`, `--cn-danger`).
- One accent colour per theme; status colours used only for status.
- Type: existing Noto Sans / Serif / Mono font packages; numbers in tabular mono.
- Motion: `motion` for state changes only (task status, card enter/leave), 150–250 ms; all disabled under
  `prefers-reduced-motion`. No decorative 3D, no animated backgrounds, no gradient walls.
- Icons: lucide for UI; existing 3D-style SVGs only on the landing page.

## 5. Rules

- Every number on a dashboard comes from persisted data; previews with sample data carry a visible "Sample data" badge.
- Scores are labelled "internal match score", never "ATS pass probability".
- Keyboard: every action reachable by Tab; Kanban has keyboard move (dnd-kit supports it); visible focus rings.
- Contrast AA in both themes; checked with axe in component tests.
- Responsive down to 390 px (existing SkillBridge check); Agent Command Center collapses graph to a list on mobile.
