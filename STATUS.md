# Implementation status

**Last verified: 2026-11-28**, on `main` at `9222d5e`. Update this file when something changes.
Per feature: [docs/FEATURE_IMPLEMENTATION_MATRIX.md](docs/FEATURE_IMPLEMENTATION_MATRIX.md). Plan:
[docs/IMPLEMENTATION_PLAN.md](docs/IMPLEMENTATION_PLAN.md). Decisions: [decision.md](decision.md).

## Summary

All modules of the specification are built in the backend and the React frontend and pass local tests with **mock**
decisions: accounts and workspaces, external applications and custom journeys, network evidence, tester knowledge,
cross-persona clusters, PDF and Jira export, audit log. **Not verified:** real-LLM runs with the new code, the
Supabase migrations 003 and 004 on the real project, a real Jira site, and any deployment.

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
| Real-LLM demo, Supabase, deployment | Not started | Needs keys, the migrations and hosting |

## Tests

`python -m pytest -q tests` from `backend/` after `npm run build` in `frontend/`. Last full run: see the line at the
bottom of this file.

## Not verified

| Item | State |
|---|---|
| 3 twins with the real LLM on v1 and v2 | Not run with this code |
| Migrations 002, 003 and 004 on Supabase | Applied; checked 2026-11-28: all 11 tables and 3 functions present. The `cancelled` status (004) and app reads and writes are not yet exercised there |
| Live LLM calls | Checked 2026-11-28: one text and one image call succeeded on each lane (`gemini_lite`, `groq_qwen`). No full run |
| `backend/seed.py` | Ran to completion against a local store with mock decisions (2026-11-28). Not run against Supabase or with `--decider llm` |
| Jira export against a real Jira site | Only against a simulated API |
| Twin generation with a real model | Only with a fake LLM |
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
| 1 | Seed Supabase (`python seed.py`) or sign up (the first account owns the `default` workspace) |
| 2 | Real-LLM 3-twin runs on v1 and v2, plus a `use_history: false` baseline |
| 3 | Deploy (Render with `SECRET_KEY`, Vercel with `VITE_API_URL`), then set `ALLOW_SIGNUP=0` |
| 4 | Connect Jira and export one accepted finding |
| 5 | Record a fallback run; rehearse the Day-1 / Day-2 demo |

Last full run: **83 passed** on 2026-11-28 (Windows, 8 min 45 s), including the browser test of the built frontend.
