# Implementation status

**Last verified: 2026-11-28**, on `main` at `5ba8928`. Update this file when something changes.
Per feature: [docs/FEATURE_IMPLEMENTATION_MATRIX.md](docs/FEATURE_IMPLEMENTATION_MATRIX.md). Plan:
[docs/IMPLEMENTATION_PLAN.md](docs/IMPLEMENTATION_PLAN.md). Decisions: [decision.md](decision.md).

## Summary

All modules of the specification are built in the backend and the React frontend. A live demo with a real LLM and
Supabase ran on 2026-11-28: results, speed and open problems are in [docs/DEMO_REPORT.md](docs/DEMO_REPORT.md).
**Not verified:** a real Jira site, any deployment, and cancellation on Supabase (needs migration 005).

## Phases

| Phase | State | How it was checked |
|---|---|---|
| 1 Backend for the UI | Done | `test_product` |
| 2 React frontend | Done | `test_frontend_e2e`: whole product in a browser, axe scan of 25 screens light and dark, 390 px width |
| 3 Network and interaction evidence | Done | `test_platform`: repeated submit confirmed by the demo backend (2 orders on v1, 1 on v2), redaction |
| 4 Human knowledge continuity | Done | `test_platform`: Day-1 notes reach the Day-2 briefing; project isolation; verification rules |
| 5 Cross-persona aggregation | Done | `test_platform`: grouping, frequency, minority floor, idempotence, review |
| 6 Applications, custom journeys, cancellation | Done | `test_platform`, `test_frontend_e2e`: URL safety, preflight, journey versions, cancel queued and running |
| 7 Accounts, workspaces, roles | Done | `test_platform`, `test_frontend_e2e`: isolation, invitations, viewer cannot write |
| 8 UI and UX polish | Done | `test_frontend_e2e` (2 passes on 2026-11-28): design tokens and self-hosted Atkinson Hyperlegible fonts, icon navigation with a phone menu, loading delays, busy buttons, toasts, inline confirmation for cancel run and remove member, error boundary, offline and expired-session notices, back links; axe light and dark, 390 px |
| Real-LLM demo on Supabase | Done except cancellation | 8 live runs, [docs/DEMO_REPORT.md](docs/DEMO_REPORT.md) |
| Deployment | Not started | Needs hosting |

## Tests

`python -m pytest -q tests` from `backend/` after `npm run build` in `frontend/`. Last full run: see the line at the
bottom of this file.

## Not verified

| Item | State |
|---|---|
| Migration `005_cancel_requested.sql` | Not applied on Supabase (checked 2026-11-28). Cancelling a run returns HTTP 503 until it is |
| Failover on a real quota error | No limit was reached; covered by unit tests and one live Groq-only run |
| Running API server | Restart it to load the speed fixes, the new model chain and the readable finding titles |
| `backend/seed.py` | Ran to completion against a local store with mock decisions (2026-11-28). Not run against Supabase or with `--decider llm` |
| Jira export against a real Jira site | Only against a simulated API |
| History effect on twins | One session with and one without history: no conclusion |
| Render and Vercel deployments | Not done |
| New UI in Safari, Firefox and on real phones | Checked only in Chromium (desktop and 390 px emulation) |
| Performance on Render (512 MB, 0.1 CPU) | Not measured; keyboard walks and the 1.2 s feedback window lengthen runs |

## Risks

| Risk | Action |
|---|---|
| Sign-up is open by default | Set `ALLOW_SIGNUP=0` after the team has accounts |
| `SECRET_KEY` unset | Links expire on restart and Jira cannot be connected; Render generates one from `render.yaml` |
| `ALLOW_PRIVATE_TARGETS=1` on a public server would expose internal networks | Use it only locally |
| DNS rebinding between preflight and browsing | Every browser request is re-checked, which narrows but does not close the window |
| A 3-persona `buy` run needs about 46 LLM decisions | Check quotas before the demo |
| Record listings read the whole kind (users, knowledge, audit) | Fine for a demo; add queries before real use |

## Next tasks

| # | Task |
|---|---|
| 1 | Apply migration 005, restart the API, cancel one run to confirm |
| 2 | Merge findings about the same element; repeat history and baseline sessions |
| 3 | Deploy (Render with `SECRET_KEY`, Vercel with `VITE_API_URL`), then set `ALLOW_SIGNUP=0` |
| 4 | Connect Jira and export one accepted finding |
| 5 | Rehearse the Day-1 / Day-2 demo. Videos recorded 2026-11-28 with `backend/record_demo.py` (live run `20261128-053908-buy-v1-5bc7`, 3 m 54 s; fallback tour of run C, 1 m 52 s) in `demo-recordings/` |

Last full run: 2026-11-28, 85 passed and the browser test failed to start its servers while other work was running; the browser test then passed alone.
