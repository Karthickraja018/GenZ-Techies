# Implementation plan

Plan for [the feature specification](../personapilot_feature_specification_v2.md), written 2026-11-28.
Per-feature status is in [FEATURE_IMPLEMENTATION_MATRIX.md](FEATURE_IMPLEMENTATION_MATRIX.md);
what has been verified is in [STATUS.md](../STATUS.md).

## Starting point

The backend already ran personas and digital twins, recorded steps and screenshots, produced
prioritized findings and accepted reviews (59 tests). There was no frontend, and no projects,
dashboard, analytics, network capture, tester memory or cross-persona aggregation.

## Phases, in dependency order

| Phase | Scope | Feature IDs | Why here |
|---|---|---|---|
| 1 Backend for the UI | Append-only review history, projects, twin editing, dashboard, analytics and heatmap, CSV export, fixed demo shop v2 | M01, PROJ-02..04, PROJ-09, TWIN-04, FIND-07/09, AN-01/02/06, HEAT-01..04, REPORT-11, DEMO-01..07 | The screens need these APIs; no change to the run lifecycle |
| 2 React frontend | Every screen over real APIs: dashboard, projects, new run, live progress, replay, findings review, report, twins, comparison, analytics, settings | Section 7, HACK-01..05 | Makes the mandatory demo usable without a terminal |
| 3 Event and evidence foundation | Playwright request/response/console capture, redaction, click-to-request correlation, repeated-submit and delayed-feedback detectors, delayed-submit demo defect with a record counter, network timeline in replay | M14, section 15.7/15.8 | Evidence has to exist before memory and aggregation can use it |
| 4 Human knowledge continuity | Knowledge items (notes, known issues, handoffs), pre-run briefing, linking new findings to known issues, rejected-finding memory | M13 | Uses findings and review history from phases 1 and 3 |
| 5 Cross-persona aggregation | Normalize and group findings, clusters, transparent ranking, cluster review, LLM only for ambiguous cases | M15 | Needs stable finding evidence |
| 6 Targets and journeys | Registered applications and environments, custom journeys with URL safety checks, preflight, cancellation | PROJ-05..08/10, JOUR-02/04/06..10, EXEC-12/14 | Testing arbitrary URLs needs SSRF protection first |
| 7 Hardening and demo | Real-LLM three-twin runs, Supabase migrations applied, Render and Vercel deployment, authorized screenshot delivery, Tab-key and zoom checks | NFR-04/06, A11Y-04/10, REPLAY-12 | Needs keys, quotas and hosting accounts |
| Later | Jira export, persona generator, resolve/verify lifecycle, workspaces and login, PDF export | REPORT-10/12, TWIN-15, FIND-12/13, PROJ-01 | Optional for the hackathon |

## Design choices for phases 1 and 2

- A **campaign** in the spec is a **run** here: journey, app version, personas or twins, now with an optional project.
- Projects are JSON documents in one `records` table (migration `003_records.sql`), also meant for phases 4 and 5.
- Review history lives inside the existing review document, so no review migration is needed.
- Applications are not added yet: the runner can only test the built-in demo shop, so registering other URLs
  would offer a control that does nothing.
- Frontend: React, TypeScript and Vite in `frontend/`, plain CSS, no UI library. In development Vite proxies
  to the API; on Vercel set `VITE_API_URL`.

## Outcome (2026-11-28)

All phases above are built and tested locally with mock decisions; the team chose login with workspaces and
external URL testing. What remains is listed in [STATUS.md](../STATUS.md).

## Open decisions for the team (answered)

1. Is a single shared `RUN_TOKEN` enough for the demo, or is login and workspace isolation (PROJ-01) required?
2. Screenshots are readable by anyone who knows the URL. Protect them before using non-demo data.
3. Should testing arbitrary external URLs be in scope for the hackathon at all (phase 6)?
