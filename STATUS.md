# Implementation status

**Last verified: 2026-11-28**, on `main` at `d7fd589` plus uncommitted changes. Update this file when something changes.
Plan: [docs/IMPLEMENTATION_PLAN.md](docs/IMPLEMENTATION_PLAN.md). Per feature:
[docs/FEATURE_IMPLEMENTATION_MATRIX.md](docs/FEATURE_IMPLEMENTATION_MATRIX.md). Design:
[docs/ARCHITECTURE.md](docs/ARCHITECTURE.md). Decisions: [decision.md](decision.md).

## Summary

Backend and React frontend work together locally with the **mock** decider. **No real-LLM run was done with the
new screens**, the **Supabase migrations 002 and 003 are not confirmed as applied**, and **nothing is verified as
deployed**.

## Phases

| Phase | State | How it was checked |
|---|---|---|
| 1 Backend for the UI (review history, projects, twin editing, dashboard, analytics, heatmap, CSV, demo v2) | Done | API, store and browser tests |
| 2 React frontend | Done | Type check, build, browser test of the demo flow, axe scan of 14 screens in light and dark, 390 px width |
| 3 Network and interaction evidence | Not started | |
| 4 Human knowledge continuity | Not started | |
| 5 Cross-persona aggregation | Not started | |
| 6 Applications, custom journeys, cancellation | Not started | |
| 7 Real-LLM demo and deployment | Not started | |

## Tests

On 2026-11-28, Windows, from `backend/`: `python -m pytest -q tests` (build the frontend first, or the browser
test is skipped). 70 passed. `npm run dev` was also checked: the dashboard loaded with no console errors.

## Not verified

| Item | State |
|---|---|
| 3 twins with the real LLM, using the new screens | Not run |
| `002_behavioural_intelligence.sql` and `003_records.sql` on the real Supabase project | Not confirmed. Without 003, project screens return "storage is unavailable" |
| Render image and deployment, Vercel deployment | Not verified |
| Benefit of behaviour history on real LLM behaviour | Not shown; earlier live sessions suggested a twin may give up sooner |

## Risks

| Risk | Action |
|---|---|
| Read endpoints and screenshots are public | Use demo data only; add authorization before anything else |
| Render free plan has 512 MB RAM and 0.1 CPU | Deploy and measure; fallback is a laptop worker |
| A 3-persona `buy` run needs about 46 LLM decisions | Build action batching; check quotas |
| Dashboard and analytics make several storage reads per run | Measure on Supabase; add bulk queries if slow |
| No recorded fallback run for the demo | Save one good real run |

## Next tasks

| # | Task | Owner |
|---|---|---|
| 1 | Run `002_behavioural_intelligence.sql` and `003_records.sql` in Supabase | |
| 2 | Full 3-twin real-LLM run on v1 and v2 through the screens, plus a `--no-history` baseline | |
| 3 | Review the changes, commit and push | |
| 4 | Deploy backend (Render) and frontend (Vercel, set `VITE_API_URL` and `CORS_ORIGINS`) | |
| 5 | Phase 3: network capture, repeated-submit detection, delayed-submit demo defect | |
| 6 | Phase 4: tester notes, known issues, pre-run briefing | |
| 7 | Phase 5: cross-persona aggregation | |
