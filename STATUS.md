# Implementation status

**Last verified: 2026-11-28**, on `main` at `8c0202e` plus uncommitted changes. Update this file when something changes.
Design: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md). Decisions: [decision.md](decision.md). Setup: [instruction.md](instruction.md).

| Mark | Meaning |
|---|---|
| ✅ Verified | Built and exercised, as described in the last column |
| 🟡 Partial | Built but incomplete, or not fully tried |
| ⬜ Not started | No code yet |

## Summary

The backend, including the digital twin subsystem, works locally. There is **no frontend**, **deployment
is not verified**, the **twin migration has not been applied to Supabase**, and a **full 3-twin run with the
real LLM has not been done**.

## Demo requirements

| Requirement | Status | What works | What is missing |
|---|---|---|---|
| R1: 3 personas complete one journey | 🟡 | Mock `register`: 3 of 3 complete. Real LLM: 1 persona on `register` | 3 personas with the real LLM. On mock `buy`, the impatient persona stops at its 14-step cap |
| R2: step-by-step replay with screenshots | 🟡 | Steps and before/after screenshots recorded and served by the API | Replay screen |
| R3: usability and accessibility findings | 🟡 | axe-core, rule detectors, LLM friction notes | Missing-label detector, real Tab-key testing, visual audit |
| R4: prioritized report | 🟡 | Scored findings, suggested fixes, markdown report | Report screen; repeated contrast findings are not merged |
| Persona library | 🟡 | 3 presets | More presets, AI generation |
| Demo app with planted issues | ✅ | `demo-shop/v1`, 7 listed issues | No planted keyboard trap or dead end |
| Human review | 🟡 | Accept or reject through the API | Review screen |
| Bonus: before/after comparison | ⬜ | | `demo-shop/v2` and comparison |
| Bonus: abandonment heatmap | ⬜ | | Patience model and view |
| Bonus: Jira export | ⬜ | | Export |

## Behavioural Intelligence Engine

| Milestone | Status | How it was checked |
|---|---|---|
| M1 Twin registry, versions, storage, API | ✅ | Unit, API and store tests; SQL on a scratch Postgres |
| M2 Observations and metrics | ✅ | Unit tests and browser runs; `hesitation` deliberately not emitted |
| M3 Twin runs, snapshots, behavioural context | ✅ | Two-session pipeline test with a scripted LLM; live Gemini sessions |
| M4 Human validation and evolution | ✅ | Unit and API tests |
| M5 Session comparison | ✅ | Pipeline and API tests |
| M5 Backend freeze | 🟡 | **Awaiting team approval of the API** |
| M6 React frontend | ⬜ | |
| M7 Demonstration with 3 twins | ⬜ | |
| Twin storage on real Supabase | 🟡 | Migration not applied; no real writes |
| Benefit of history on real LLM behaviour | 🟡 | **Not shown.** 6 live sessions; history may make a twin give up sooner |

## Components

| Component | Status | How it was checked |
|---|---|---|
| LLM gateway: pacing, validation, repair, fallback | ✅ | Tests with fake HTTP responses; fallback not triggered live |
| Gemini adapter (`gemini-3.5-flash-lite`) | ✅ | Real run: `register`, 1 persona, completed |
| Groq adapter (`qwen/qwen3.8-27b`) | ✅ | Real run with Gemini disabled, completed |
| Daily quota counters, decision cache, circuit breaker | ⬜ | |
| Action batching, shared visual audit | ⬜ | |
| Async agent loop, success check, crash handling | ✅ | Tests in headless Chromium |
| Findings engine and report | 🟡 | Tests and mock runs; gaps listed under R3 and R4 |
| Persona generator and patience model | ⬜ | |
| REST API and queue worker | ✅ | End-to-end test with the mock decider and local storage |
| Local file storage | ✅ | Tests |
| Supabase storage | 🟡 | Connected; 5 tables and private bucket readable. **No run written to it yet** |
| Dockerfile and `render.yaml` | 🟡 | Pushed. Image never built here |
| Render deployment | 🟡 | **Unverified**: no deployed URL recorded |
| React frontend and Vercel deployment | ⬜ | |

## Tests

59 passed on 2026-11-28 (`python -m pytest -q tests` from `backend/`), on Windows.

## Local configuration

| Setting | State |
|---|---|
| `GEMINI_API_KEY`, `GROQ_API_KEY` | Set, both worked |
| `SUPABASE_URL`, `SUPABASE_KEY` | Project URL and secret key set, reads work |
| `RUN_TOKEN` | Empty, so the local API needs no token |
| `CORS_ORIGINS` | Set |

## Risks

| Risk | Action |
|---|---|
| Render free plan has 512 MB RAM; mock run peaked near 316 MB private, 475 MB resident on Windows | Deploy and measure; fallback is a laptop worker |
| Render free plan has 0.1 CPU; run time unknown | Time a run after deployment |
| A 3-persona `buy` run needs about 46 LLM decisions | Build action batching; check quotas |
| Gemini limits in `llm.yaml` are third-party figures | Compare with AI Studio |
| Groq model is a preview | Keep Gemini as primary |
| No recorded fallback run for the demo | Save one good real run |

## Next tasks

| # | Task | Owner |
|---|---|---|
| 1 | Run `002_behavioural_intelligence.sql` in Supabase; run one mock twin run that writes to it | |
| 2 | Review and approve the API freeze | |
| 3 | Commit and push; deploy to Render; check `/api/status` and `/api/twins`; time a run | |
| 4 | Build the frontend (sections A to G of the brief) | |
| 5 | Decide the demo journey: with the real LLM the Explorer twin often stops at the unclear `+` button | |
| 6 | Full 3-twin run with the real LLM, twice, plus a `--no-history` baseline | |
| 7 | Action batching (quota), visual audit, missing-label detector, merge repeated findings | |
| 8 | Record a fallback run; rehearse | |
