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
| 5 Cross-persona aggregation | Done | `test_findings`, `test_platform`: LLM grouping, validation, idempotence, review |
| 6 Applications, custom journeys, cancellation | Done | `test_platform`, `test_frontend_e2e`: URL safety, preflight, journey versions, cancel queued and running |
| 7 Accounts, workspaces, roles | Done | `test_platform`, `test_frontend_e2e`: isolation, invitations, viewer cannot write |
| 8 UI and UX polish | Done | `test_frontend_e2e` (2 passes on 2026-11-28): design tokens and self-hosted Atkinson Hyperlegible fonts, icon navigation with a phone menu, loading delays, busy buttons, toasts, inline confirmation for cancel run and remove member, error boundary, offline and expired-session notices, back links; axe light and dark, 390 px |
| Real-LLM demo on Supabase | Done except cancellation | 8 live runs, [docs/DEMO_REPORT.md](docs/DEMO_REPORT.md) |
| Several API keys per provider (AI providers page) | Done | `test_llm`, `test_llm_keys` (2026-12-01); browser check on a local store: a wrong Groq key was rejected live and the request succeeded on the server key. No Gemini call; no real quota limit reached; not run against Supabase |
| LLM-only findings (rules, mock mode, seed scripts and automated accessibility checks removed) | Done | `test_findings` with a fake model; one live run on 2026-12-01 with Groq text models on a local store: 5 findings, 4 groups |
| AI orchestration and token budget (fitting, resized screenshots, screen notes, ledger, second opinion, screenshot check, re-analysis, eval harness) | Done | `test_ai`; one live before/after run each on 2026-12-02 (Groq only, 2 participants, v1 buy): tokens per decision 1,457 → 1,230 (−16 %); run total 84,894 → 53,147, partly because the participants stopped earlier (24 steps against 51); second analyses and screenshot checks added 23,000 tokens; no 413 errors in either. The Groq vision model was rate limited, so 20 of 24 decisions and all analyses came from text-only models; only the screenshot checks saw images. Prompt cache hits: 3,072 tokens. `eval/eval_findings.py` written but not run |
| Real-site journey (automationexercise.com, search and add to cart, 2 participants) | Done | 2026-12-02, real LLM, local store: the mouse participant completed in 3 steps; the keyboard participant at 200 % zoom could not add the product. Findings name it ("Add to cart does not respond to input"); checked by hand: the links have no href or tabindex, so Tab never reaches them. The screenshot check removed the mouse participant from that finding. Amazon not used: its terms forbid automated access |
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
| Finding quality | Not measured: no comparison against `demo-shop/planted_issues.json` since the rules were removed |
| Screenshots in the analysis | `GEMINI_API_KEY` is empty here; the live run was answered by text-only models |
| Data stored before 2026-12-01 | Reports made by the removed rules are in the old format and the new screens cannot read them |
| Jira export against a real Jira site | Only against a simulated API |
| History effect on twins | One session with and one without history: no conclusion |
| Render and Vercel deployments | Not done |
| New UI in Safari, Firefox and on real phones | Checked only in Chromium (desktop and 390 px emulation) |
| Performance on Render (512 MB, 0.1 CPU) | Not measured; the 1.2 s feedback window lengthens runs |

## Risks

| Risk | Action |
|---|---|
| Sign-up is open by default | Set `ALLOW_SIGNUP=0` after the team has accounts |
| `SECRET_KEY` unset | Links expire on restart, Jira cannot be connected and API keys cannot be saved; Render generates one from `render.yaml` |
| Servers sharing a database with different `SECRET_KEY` values | Keys saved by one show as unreadable on the other |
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
