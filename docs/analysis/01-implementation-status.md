# What is implemented

Commit `abc4004`, checked 2026-12-02.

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
| R3: usability and accessibility findings with explanations | Partial | LLM-written, evidence-cited. No deterministic accessibility checks; text-only fallback models cannot judge visuals (FID-02) |
| R4: prioritized report with severity and fixes | Built | Findings screen, Markdown, PDF, CSV |
| Persona library | Built | 3 presets plus editable, versioned digital twins |
| Demo app with planted issues | Built | `demo-shop/v1` (11 listed problems), fixed `v2` |
| Human review step | Built | Accept, reject with reason, reset, full history |
| Bonus: before/after comparison | Built | Compare screen |
| Bonus: abandonment heatmap | Built | Analytics screen |
| Bonus: Jira export | Partial | Tested against a simulated Jira only; duplicates on re-export (BUG-06) |

## 2. Features by module

### Accounts, workspaces and security

| Capability | Status | Notes |
|---|---|---|
| Register, sign in, sign out | Built | scrypt, 7-day sessions |
| Profile and password change | Partial | Other sessions stay signed in (SEC-04) |
| Workspaces, switching | Built | |
| Roles: owner, member, viewer | Built | Enforced on the server |
| Single-use invitation codes | Built | Sent outside the app |
| Member role change and removal | Partial | A removed user is locked out (BUG-01) |
| Activity log | Partial | Writes and exports only; truncation risk (SCL-01) |
| Workspace isolation | Built | |
| Password reset, email verification, SSO | Missing | |

### Targets and journeys

| Capability | Status | Notes |
|---|---|---|
| Projects with archive | Built | |
| Applications with 1 to 6 environments | Built | |
| Reachability check before a run | Built | Redirect hops verified |
| Custom journeys: versions, duplicate, deactivate | Built | Success by URL, text, selector |
| Built-in journeys `register`, `buy` | Built | |
| "Expected max pages" | Missing | Field is stored and shown but unused (BUG-07) |
| Private-network protection | Partial | **Bypassable (SEC-01)** |
| Authenticated target applications | Missing | No login set-up or secret storage; only plain test data |

### Execution

| Capability | Status | Notes |
|---|---|---|
| Database queue with one worker, heartbeats, stale-run failure | Built | |
| Agent loop with 8 actions and validation | Built | |
| Viewport, zoom, keyboard-only, step and repeat limits | Partial | Keyboard and zoom are approximations (FID-01) |
| Screen reader, touch, slow network | Missing | Reported as unsupported by `/api/status` |
| Live progress | Built | 2 s polling |
| Cancel | Partial | Ignored during analysis (BUG-03); Supabase needs migration 005 |
| Resilience to single failures | Partial | BUG-04 |
| Command-line runner | Built | `run_agent.py` |
| Scheduled or CI-triggered runs | Missing | The API and `RUN_TOKEN` allow scripting |

### Evidence and replay

| Capability | Status |
|---|---|
| Screenshots before, after and at the goal | Built |
| Action timing, visible-feedback delay, control state, focus visibility | Built |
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
| Re-analysis from stored evidence | Partial | API only, no screen (SCL-06) |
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
| Known-issue matching and verification | Partial | **Absence evidence is wrong (BUG-02)** |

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
| Dashboard | Partial | Cancelled runs labelled failed (BUG-09) |
| Analytics and heatmap | Partial | Version filter limited to v1, v2 (BUG-08) |
| Run comparison | Built | |
| Markdown, CSV, PDF | Partial | Evidence links unusable, no images (BUG-05) |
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

API operations with no screen: re-analyse, interaction events (list and single), single issue cluster, project
known-issues.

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
| `npm run build` (type check and build) | Passed |
| `pytest -q tests` (full suite, about 8.7 minutes) | **126 passed, 2 failed** |
| The 2 failures | `test_agent`, "Page.screenshot: Timeout 30000ms exceeded" |
| `pytest tests/test_agent.py` alone | 11 passed, so the failures are intermittent |
| Targeted reproductions | SEC-01, SEC-04 (password), BUG-01, BUG-02, BUG-03, BUG-09, BUG-10 (HTTP 500) |
| Real LLM, Supabase, Jira, deployment | **Not checked.** [STATUS.md](../../STATUS.md) records earlier live runs |
| Performance, load, penetration testing, other browsers | Not checked |
