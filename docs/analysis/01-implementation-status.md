# What is implemented

Commit `abc4004`, checked 2026-12-02. Updated the same day after the fixes in [06-improvements.md](06-improvements.md); the
status words below describe the code as it is now.

| Status | Meaning |
|---|---|
| **Built** | In the code and exercised by the automated tests, which use a **fake model** and local file storage |
| **Partial** | Works with a gap or defect (see the issue id in [06-improvements.md](06-improvements.md)) |
| **Missing** | Not in the code |

"Built" does not mean verified with a real model, a real database or a deployment. See
[Verification](#6-verification) for what was checked.

## 1. Hackathon requirements

| Requirement | Status | How |
|---|---|---|
| R1: at least 3 personas complete a journey | Partial | The system runs 1 to 8 participants; whether they complete depends on the model. In the [2026-11-28 live runs](../DEMO_REPORT.md), all 3 twins completed checkout on v2, while only 1 of 15 sessions completed on the flawed v1 |
| R2: step-by-step replay with screenshots | Built | Replay screen with before and after images, timing and network |
| R3: usability and accessibility findings with explanations | Partial | LLM-written, evidence-cited. Axe results and a Tab walk are recorded as evidence on each page; text-only fallback models still cannot judge visuals |
| R4: prioritized report with severity and fixes | Built | Findings screen, Markdown, PDF, CSV |
| Persona library | Built | 3 presets plus editable, versioned digital twins |
| Demo app with planted issues | Built | `demo-shop/v1` (11 listed problems), fixed `v2` |
| Human review step | Built | Accept, reject with reason, reset, full history |
| Bonus: before/after comparison | Built | Compare screen |
| Bonus: abandonment heatmap | Built | Analytics screen |
| Bonus: Jira export | Partial | Tested against a simulated Jira only. A finding exported once is skipped on re-export |

## 2. Features by module

### Accounts, workspaces and security

| Capability | Status | Notes |
|---|---|---|
| Register, sign in, sign out | Built | scrypt, 7-day sessions |
| Profile and password change | Built | A password change signs out the other sessions |
| Workspaces, switching | Built | |
| Roles: owner, member, viewer | Built | Enforced on the server |
| Single-use invitation codes | Built | Sent outside the app |
| Member role change and removal | Built | A removed person can sign in and join or create another workspace |
| Account, workspace and run deletion | Built | `DELETE` endpoints; `RETENTION_DAYS` removes old runs |
| Activity log | Built | Writes, exports and deletions; sign-in is not logged. Lists are paged on Supabase (not tried on a real project) |
| Workspace isolation | Built | The server's own LLM keys are used only by the workspaces the operator names |
| Sign-in and sign-up abuse limits | Built | Counted in the store, per e-mail and address, per address, per e-mail |
| Password reset, email verification, SSO | Missing | |

### Targets and journeys

| Capability | Status | Notes |
|---|---|---|
| Projects with archive | Built | |
| Applications with 1 to 6 environments | Built | |
| Reachability check before a run | Built | Redirect hops verified |
| Custom journeys: versions, duplicate, deactivate | Built | Success by URL, text, selector |
| Built-in journeys `register`, `buy` | Built | |
| "Expected max pages" | Built | The analysis is told how many pages the participant visited against it |
| Private-network protection | Built | Every browser connection goes through a filtering proxy; confined to the tested site (regression tests reproduce redirect, WebSocket and tunnel attempts). Not tried on a deployed host |
| Authenticated target applications | Missing | No login set-up or secret storage; only plain test data |

### Execution

| Capability | Status | Notes |
|---|---|---|
| Database queue with one worker, heartbeats, stale-run failure | Built | |
| Agent loop with 8 actions and validation | Built | |
| Viewport, zoom, keyboard-only, step and repeat limits | Built | Real browser zoom; keyboard-only participants press Tab and use keys. Controls in shadow DOM and frames are seen; at most 80 listed per page |
| Screen reader, touch, slow network | Missing | Reported as unsupported by `/api/status` |
| Live progress | Built | 2 s polling |
| Cancel | Built | Also stops the analysis; Supabase needs migration 005 |
| Resilience to single failures | Built | A missing screenshot is skipped; one failing participant, or the time limit, no longer discards the run |
| Command-line runner | Built | `run_agent.py` |
| Queue worker apart from the API, several loops | Built | `python -m app.worker`, `WORKER_CONCURRENCY` |
| Scheduled or CI-triggered runs | Missing | The API and `RUN_TOKEN` allow scripting |

### Evidence and replay

| Capability | Status |
|---|---|
| Screenshots before, after and at the goal | Built |
| Action timing, visible-feedback delay, control state, focus visibility | Built |
| Axe results and a Tab walk once per page | Built |
| Network and console capture with redaction | Built |
| Server-side order count for the demo shop | Built |
| Timeline, keyboard navigation, links to findings | Built |

### AI

| Capability | Status | Notes |
|---|---|---|
| Gateway with 5 model lanes, fallback and repair | Built | |
| Several keys per provider, encrypted, with rotation | Built | |
| Rate pacing, request fitting, estimate calibration | Built | In memory |
| Token budget per run and usage report | Built | |
| Screen notes, prompt prefix caching, image resize | Built | |
| Analysis, second opinion, merge, screenshot check, discarded list | Built | Quality not measured (ENG-01) |
| Re-analysis from stored evidence | Built | Background job with a status endpoint and an "Analyse again" button |
| Twin drafting from a description | Built | Not covered with a real model |
| Daily quota counters, batched actions | Missing | Listed as planned in the existing architecture note |

### Review, aggregation and knowledge

| Capability | Status | Notes |
|---|---|---|
| Review with history, filters, workspace-wide findings list | Built | |
| Issue clusters with review and member removal | Built | |
| Recurring issues across runs | Partial | Depends on the model reusing keys |
| Notes, known issues, handoffs, fix notes | Built | |
| Search and 7-day summary with open work | Built | |
| Pre-run briefing | Built | |
| Known-issue matching and verification | Built | "Not observed" counts only for the same journey and application, when the page was reached |

### Digital twins

| Capability | Status |
|---|---|
| Presets, create, edit, duplicate, archive, versions | Built |
| Observations and metrics computed by rules | Built |
| Human validation | Built |
| Accepted history in prompts, baseline switch | Built |
| Evolution proposals with approval | Built |
| Evidence that history changes behaviour usefully | Not established |

### Reporting and analytics

| Capability | Status | Notes |
|---|---|---|
| Dashboard | Built | |
| Analytics and heatmap | Built | Version filter lists the versions that exist |
| Run comparison | Built | |
| Markdown, CSV, PDF | Built | Evidence links open the replay; the PDF shows a screenshot per finding |
| Metrics | Built | `GET /api/metrics` (JSON or Prometheus text) for the operator |
| Trend charts | Missing | |

## 3. Screens

| Route | Screen | Main API calls |
|---|---|---|
| (signed out) | Sign in, create account | `/api/auth/*` |
| `/` | Dashboard | `/api/dashboard` |
| `/projects`, `/projects/:id` | Projects and project knowledge | `/api/projects*`, knowledge, search, summary, recurring |
| `/knowledge/:id` | Knowledge item | `/api/knowledge/{id}` |
| `/applications`, `/applications/:id` | Applications | `/api/applications*` |
| `/journeys`, `/journeys/new`, `/journeys/:id`, `.../edit` | Journeys | `/api/journeys*` |
| `/runs/new` | New test run | `/api/runs`, status, llm, twins |
| `/runs`, `/runs/:id` | Runs, run overview, exports, Jira | `/api/runs*` |
| `/runs/:id/replay` | Replay | replay, network-events |
| `/runs/:id/findings` | Review | findings, review, notes |
| `/runs/:id/clusters` | Common issues | issue-clusters, aggregate |
| `/findings` | All findings | `/api/findings` |
| `/twins`, `/twins/new`, `/twins/:id`, `.../edit` | Digital twins | `/api/twins*` |
| `/analytics` | Analytics and heatmap | `/api/analytics` |
| `/compare` | Compare runs | compare |
| `/ai-providers` | API keys and models | `/api/llm*` |
| `/settings` | Profile, workspace, Jira, server status | auth, workspaces, integrations, status |
| `/audit` | Activity log | `/api/audit` |
| any | Jump palette (Ctrl+K), theme switch | lists |

API operations with no screen: interaction events (list and single), single issue cluster, project known-issues, metrics.
Screens added: "You are not in a workspace" (after removal), "Analyse again" and "Delete run" on the run page, "Delete
data" under Settings, allowed hosts on an environment.

## 4. Demo shop and presets

| Preset | Browser | Steps | Same-action limit |
|---|---|---|---|
| `first_time`: careful first-time visitor | mouse, 100 % | 30 | 3 |
| `low_vision`: 200 % zoom, keyboard only | keyboard, 200 % | 35 | 3 |
| `impatient`: wants the fastest path | mouse, 100 % | 14 | 2 |

Planted problems in v1 ([planted_issues.json](../../demo-shop/planted_issues.json)): vague labels, unlabelled inputs
and unhelpful errors, tiny low-contrast text, ambiguous "+" button, long checkout with repeated address, "Invalid
input" error, small targets, unnamed icon button, keyboard-unreachable coupon, missing focus outline, slow order
submit that allows duplicates.

## 5. Tests

| File | Covers |
|---|---|
| `test_agent` | Agent loop and outcomes in a real browser |
| `test_ai` | Fitting, budget, digest, second opinion, verification, re-analysis |
| `test_api` | Guards and a full run through the API |
| `test_behaviour`, `test_twins_flow` | Twins, observations, metrics, evolution, history |
| `test_findings` | Findings, merge, clusters, no-model behaviour |
| `test_llm`, `test_llm_keys` | Gateway routing, limits, key storage |
| `test_platform` | Accounts, isolation, URL safety, network evidence, knowledge, Jira |
| `test_product` | Projects, review history, dashboard, analytics |
| `test_store` | Local and Supabase request behaviour |
| `test_frontend_e2e` | Whole product in a browser, accessibility scan |

## 6. Verification

| Check | Result on 2026-12-02 |
|---|---|
| `npm run build` (type check and build) | Passed (before and after the fixes) |
| `pytest -q tests` (whole suite, about 12 minutes, including the browser tests) | **212 passed, 0 failed.** Before the fixes: 126 passed, 2 failed intermittently on a screenshot timeout |
| New tests | `test_egress` (7), `test_hardening` (29), `test_fidelity` (9), `test_eval` (2), `test_frontend_flows` (3), and additions to `test_store`, `test_platform` |
| Live measurement of finding quality | Once, with Gemini and Groq: v1 recall 0.60, 75 % of findings matched a planted problem; v2: 1 of 2 findings still matched one. See [06-improvements.md](06-improvements.md#eng-01) and [eval-results.json](eval-results.json) |
| `ruff`, `mypy` | **Not run** (the packages could not be installed in the session). The CI workflow runs them |
| Real Supabase, Jira, deployment | **Not checked.** The store is tested against a simulated transport and local files |
| Performance, load, penetration testing, other browsers | Not checked |
