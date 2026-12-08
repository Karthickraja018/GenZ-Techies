# API reference

PersonaPilot API at commit `abc4004`: **89 operations on 71 paths**. Machine-readable version:
[openapi.json](openapi.json) (also served live at `/openapi.json`, with a UI at `/docs`). The generated file describes
parameters and request bodies; response bodies are not typed in the code, so they are described here.

**Groups:** [System](#2-system) · [Auth](#3-authentication) · [Workspaces](#4-workspaces-and-audit) ·
[Projects](#5-projects) · [Applications](#6-applications) · [Journeys](#7-journeys-and-personas) ·
[Runs](#8-runs) · [Evidence](#9-replay-and-evidence) · [Findings](#10-findings-review-and-reports) ·
[Clusters](#11-issue-clusters) · [Jira](#12-jira) · [Knowledge](#13-tester-knowledge) ·
[Twins](#14-digital-twins) · [Comparison](#15-comparison) · [Analytics](#16-dashboard-and-analytics) ·
[AI providers](#17-ai-providers)

## 1. Conventions

| Item | Rule |
|---|---|
| Base URL | `http://localhost:8000` locally |
| Format | JSON in and out, except screenshots, Markdown, CSV and PDF |
| Sign-in | `Authorization: Bearer <token>` from register or login, valid 7 days |
| Workspace | `X-Workspace: <id>`; defaults to the user's first workspace |
| Service credential | `X-Run-Token: <RUN_TOKEN>` acts as owner of the `default` workspace |
| Times | Unix epoch seconds; step and network times in milliseconds |
| Isolation | Items of another workspace answer `404` |
| Pagination | None. Some lists are capped, as noted |
| Strict bodies | Most bodies reject unknown fields (`422`). `POST /api/runs` and finding review ignore them |

**Roles** used below: `public` (no sign-in), `any` (any member, including viewer), `writer` (member or owner),
`owner`.

**Errors** are `{"detail": "..."}`; for `422`, `detail` is a list of `{loc, msg, type}`.

| Status | Meaning |
|---|---|
| 400 | Rule violated |
| 401 | Not signed in or session expired |
| 403 | Role too low, or not a member |
| 404 | Not found in this workspace |
| 409 | Conflict: duplicate, wrong state, or version changed |
| 422 | Invalid fields |
| 429 | Too many active runs, the daily run limit, or too many failed sign-ins or sign-ups (`Retry-After` says when to try again) |
| 502 / 503 | Model reply unusable / storage or model unavailable |

Every `any`, `writer` and `owner` endpoint can return 401 and 403; these are not repeated below.

### Quick start

```bash
# 1. Create an account (first one owns the "default" workspace)
curl -X POST http://localhost:8000/api/auth/register -H "Content-Type: application/json" \
  -d '{"email":"qa@example.com","password":"change-me-123","name":"QA"}'

# 2. Queue a run with the returned token (needs an LLM key on the server or in the workspace)
curl -X POST http://localhost:8000/api/runs -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
  -d '{"journey":"buy","version":"v1","twins":["first_time","low_vision","impatient"]}'

# 3. Poll, then read the findings
curl -H "Authorization: Bearer $TOKEN" http://localhost:8000/api/runs/$RUN_ID
curl -H "Authorization: Bearer $TOKEN" http://localhost:8000/api/runs/$RUN_ID/findings
```

## 2. System

| Method and path | Role | Purpose |
|---|---|---|
| `GET /healthz` | public | `{"ok": true}` |
| `GET /api/status` | public | Health and server settings, no secrets |
| `GET /screenshots/{run_id}/{persona_id}/{name}` | signed link or any | JPEG. Query `exp`, `sig`; without a valid signature, normal sign-in and ownership. `404` |
| `GET /api/metrics` | operator | Query `format` = `json` (default) or `prometheus`. Requests by method and status class, latency, uptime, runs by state, queue depth, worker age. Only the service token or an owner of the `default` workspace; `403` otherwise |
| `POST /demo-api/orders` | public | Demo shop order. Header `X-PP-Session`; body `{items?, delay_ms? (max 5000), idempotency_key?}`; returns `{order_id, repeat}` |
| `GET /demo-api/orders` | public | Query `session`; returns `{session, count, order_ids}` |

`/docs` and `/openapi.json` are served only when `EXPOSE_API_DOCS=1`.

`GET /api/status` returns `store`, `store_health {ok, error?, missing?[]}` (`missing` names an SQL migration that was not run), `llm_lanes[] {name, model, rpm, vision}` (server keys
only), `token_required`, `auth {signup}` (true while a person may register without an invitation), `worker_enabled`, `worker_last_poll_s`, `shop_versions`,
`max_active_runs`, `max_runs_per_day`, `token_budget`, `limits {...}`, `browser {...}`,
`external_targets {private_addresses_allowed}`, `secret_key_configured`.

## 3. Authentication

| Method and path | Role | Purpose | Success |
|---|---|---|---|
| `POST /api/auth/register` | public | Create account | 201 session |
| `POST /api/auth/login` | public | Sign in | 200 session |
| `POST /api/auth/logout` | public (uses bearer) | End this session (the session is deleted) | 204 |
| `GET /api/auth/me` | any | Current user | 200 |
| `PATCH /api/auth/me` | any | Change name or password; a new password ends every other session | 200 |
| `DELETE /api/auth/me` | any | Delete the account (body `{current_password}`) | 204 |

| Body | Fields |
|---|---|
| register | `email` (≤254), `password` (8 to 200), `name` (1 to 60), `workspace_name?` (≤80), `invite_code?` (≤100) |
| login | `email`, `password` |
| edit me | `name?`, `new_password?` (8 to 200), `current_password?` (required with a new password) |

Session response:

```json
{"token": "...", "expires_at": 1767000000.0,
 "user": {"id": "usr_1a2b", "email": "qa@example.com", "name": "QA", "created_at": 1766000000.0},
 "workspaces": [{"id": "default", "name": "QA's workspace", "role": "owner"}]}
```

`me` returns `user`, `workspaces` and, on GET, `workspace_id` and `role`. Both are `null` for a person who belongs to no
workspace (removed from their only one): they can still sign in and then create or join one. A stale `X-Workspace`
header is ignored by `me`.

Sign-up is open to anyone only while no account exists, unless the operator sets `ALLOW_SIGNUP=1`; with `BOOTSTRAP_CODE`
set, the first account must send it as `invite_code`.

Errors: register `400` bad invitation, `403` sign-up closed or wrong setup code, `409` email exists, `429` after 10
sign-ups an hour from one address. Login `401`; `429` after 5 failures in 5 minutes for the same e-mail and address, 30
from one address, or 60 an hour for one e-mail. Edit `400` wrong current password or service token. Delete `400`
wrong password, `409` the person is the only owner of a workspace that has other members.

## 4. Workspaces and audit

| Method and path | Role | Body or query | Returns | Errors |
|---|---|---|---|---|
| `POST /api/workspaces` | any (no workspace needed) | `{name}` (1 to 80) | 201 `{id, name, role}` | 400 service token |
| `GET /api/workspaces/current` | any | | `{id, name, role, created_at, members[], invites[]}` | |
| `PATCH /api/workspaces/current` | owner | `{name}` | `{id, name}` | |
| `POST /api/workspaces/current/invites` | owner | `{role?}` (default `member`) | 201 `{code, role, expires_at}`; code shown once | |
| `POST /api/workspaces/join` | any (no workspace needed) | `{code}` (the code is in the body, not the URL) | `{id, name, role}` | 400 invalid, 409 already a member |
| `PATCH /api/workspaces/current/members/{user_id}` | owner | `{role}` | `{user_id, role}` | 404, 400 last owner |
| `DELETE /api/workspaces/current/members/{user_id}` | owner | | 204 | 404, 400 last owner |
| `DELETE /api/workspaces/current` | owner | query `confirm` = the workspace's name | 204; removes every run, screenshot, project, journey, note, key and twin of the workspace | 400 wrong name, 409 a run is in progress |
| `GET /api/audit` | any | `limit` 1 to 500 (200) | newest first: `{id, created_at, workspace_id, actor, action, resource, detail}` | |

## 5. Projects

| Method and path | Role | Body or query | Returns | Errors |
|---|---|---|---|---|
| `GET /api/projects` | any | `include_archived` | list | |
| `POST /api/projects` | writer | `{name (1-80), description? (600), client_label? (80)}` | 201 project | 409 duplicate name |
| `GET /api/projects/{project_id}` | any | | project | 404 |
| `PATCH /api/projects/{project_id}` | writer | any of `name, description, client_label, archived` | project | 400 nothing, 404, 409 |
| `DELETE /api/projects/{project_id}` | owner | query `delete_runs` (default false) | 204; removes the project and its notes | 404, 409 it has runs (send `delete_runs=true`) or one is in progress |

Project: `{id, workspace_id, name, description, client_label, archived, created_at, updated_at, run_count, last_run_at}`.

## 6. Applications

| Method and path | Role | Body or query | Returns | Errors |
|---|---|---|---|---|
| `GET /api/applications` | any | `include_archived`, `project_id` | list; grouped duplicates are left out | |
| `POST /api/quick-start/target` | writer | `{url? or application_id?, environment_id?, project_id? or project_name?}` | `{application, environment_id, project, created{application, project}}`; reuses the application for the same website and the project of the same name | 400 unreachable (nothing added), 409 archived match |
| `GET /api/applications/duplicates` | any | | `[{keep, others[]}]` records for one website | |
| `POST /api/applications/merge-duplicates` | writer | | `{merged}`; moves journeys and knowledge to `keep`, archives the others (`merged_into`) | |
| `POST /api/applications` | writer | see below | 201 application | 400 duplicate environment names, 404 project, 422 URL |
| `GET /api/applications/{app_id}` | any | | application | 404 |
| `PATCH /api/applications/{app_id}` | writer | `name?, description?, environments?, archived?` | application | 400, 404, 422 |
| `POST /api/applications/{app_id}/environments/{env_id}/check` | any | query `path` | preflight | 404 |
| `POST /api/applications/{app_id}/environments/{env_id}/scan` | writer | `{start_path?}` | `{ok, pages[{path, title, headings, forms, links, buttons}], notes, blocked, seconds}`; read only, up to 8 pages, 25 s | 404, 422 absolute path, 429 a scan is running |
| `POST /api/applications/{app_id}/environments/{env_id}/check-success` | writer | `{path, success}` | `{ok, matched, url, failed[], reason}` | 404, 429 |

```json
{"name": "Store", "project_id": null, "description": "",
 "environments": [{"name": "Staging", "base_url": "https://staging.example.com",
                   "allowed_hosts": ["login.example.com"]}]}
```

`environments`: 1 to 6; `name` 1 to 40; `base_url` http or https, no credentials; `allowed_hosts` (up to 10 host names,
optional). The environment `id` is generated (`env_...`) and stays when an environment keeps its name on edit. A run
may visit the environment's host, its subdomains and the allowed hosts; the session ends as `abandoned` when a page on
any other host is reached.
Preflight: `{ok, url, status?, ms?, content_type?, reason?}`; it answers `200` even when the site is unreachable.

## 7. Journeys and personas

| Method and path | Role | Body or query | Returns | Errors |
|---|---|---|---|---|
| `GET /api/personas` | any | | 3 preset personas | |
| `GET /api/journeys` | any | `application_id`, `include_inactive` | built-in and custom | |
| `POST /api/journeys` | writer | journey | 201 | 404 application |
| `POST /api/journeys/draft` | writer | `{application_id, description (5-500), pages[] from a scan}` | `{draft, model, status}`, not saved; start page is one of the scanned pages | 400 no key, 404, 502 |
| `GET /api/journeys/{journey_id}` | any | | journey plus `history[]` | 404 |
| `PATCH /api/journeys/{journey_id}` | writer | journey plus `change_reason` (1-300), `expected_version` | new version | 400 built-in or moved, 409 changed |
| `POST /api/journeys/{journey_id}/status` | writer | `{active}` | journey | 400 built-in, 404 |
| `POST /api/journeys/{journey_id}/duplicate` | writer | `application_id?` | 201 copy | 400 demo shop target, 404 |

| Journey field | Rules |
|---|---|
| `name` | 1 to 80 |
| `application_id` | registered application |
| `goal` | 5 to 500 |
| `start_path` | relative, ≤300 |
| `success` | `{url_contains (required), text_contains?, selector?}` |
| `test_data` | up to 12 strings (key ≤40, value ≤200); sent to the model |
| `max_steps` | 1 to 60 (30) |
| `expected_max_pages` | 1 to 50; the analysis is told how many pages a participant visited against this |
| `reference_actions` | 1 to 100; used for task efficiency |
| `direct_path` | up to 30 page names; used for exploration metrics |

Built-in journeys: `register` and `buy` (`application_id` `demo-shop`).

## 8. Runs

| Method and path | Role | Body or query | Returns | Errors |
|---|---|---|---|---|
| `POST /api/runs` | writer | see below | 202 `{run_id, status}` | 400, 404, 422, 429 |
| `GET /api/runs` | any | `project_id` | newest first; 50, or up to 1,000 with a project | |
| `GET /api/runs/{run_id}` | any | | run, with live participant summary | 404 |
| `POST /api/runs/{run_id}/cancel` | writer | | `{run_id, cancel_requested}`; honoured while participants run and while findings are written | 404, 409 already finished |
| `DELETE /api/runs/{run_id}` | owner | | 204; removes evidence, screenshots, findings, reviews, clusters | 404, 409 still in progress |
| `GET /api/runs/{run_id}/briefing` | any | | `{status, items[], text, chars?, candidates?}` | 404 |
| `GET /api/runs/{run_id}/llm-usage` | any | | `{sessions[], screen_notes}` | 404 |
| `GET /api/runs/{run_id}/metrics` | any | | see section 10 | 404 |
| `POST /api/runs/{run_id}/reanalyse` | writer | | 202 `{run_id, status: "running"}`; a background job | 404, 409 not done, reviewed, or already running |
| `GET /api/runs/{run_id}/reanalysis` | any | | `{status: idle|running|done|failed, started_at?, finished_at?, total_findings?, error?, by?}` | 404 |

| `POST /api/runs` field | Default | Rules |
|---|---|---|
| `journey` | `buy` | built-in or custom id |
| `personas` | the 3 presets | 1 to 8; do not send together with `twins` |
| `twins` | none | 1 to 8 active twin ids |
| `use_history` | true | twins only; false gives a baseline |
| `version` | `v1` | demo shop `v1` or `v2`; for applications a build label (`A-Z a-z 0-9 . _ -`) |
| `project_id` | none | not archived |
| `application_id`, `environment_id` | none | required for custom journeys |

`429`: this workspace has 3 runs waiting or running, has started 40 in 24 hours, or the server has 10 (`MAX_ACTIVE_RUNS_TOTAL`).
`400` covers: unknown or repeated participants, inactive journey, archived project or application, no model key,
journey and application mismatch, failed preflight.

Run object:

```json
{"id": "20261201-101500-buy-v1-9f3a", "run_id": "20261201-101500-buy-v1-9f3a",
 "status": "done", "request": {"journey": "buy", "version": "v1", "personas": ["first_time"]},
 "summary": [{"persona": "first_time", "journey": "buy", "outcome": "completed",
              "reason": "goal page reached", "steps": 14, "duration_s": 61.2}],
 "finding_count": 5, "error": null, "created_at": 1767000000.0, "heartbeat_at": 1767000050.0,
 "finished_at": 1767000090.0, "cancel_requested": false}
```

The list endpoint adds `personas`, `completed` and `findings`.

## 9. Replay and evidence

| Method and path | Role | Query | Returns |
|---|---|---|---|
| `GET /api/runs/{run_id}/replay` | any | `persona` | per participant: `{persona, journey, outcome, reason, steps, duration_s, events[], console[], capture, ground_truth, blocked_requests[]}`; events carry `screenshot_url`, `screenshot_after_url`, `network_count` |
| `GET /api/runs/{run_id}/network-events` | any | `persona`, `step` | requests, responses, failures and navigations, by time |
| `GET /api/runs/{run_id}/interaction-events` | any | `persona` | one row per action with timing and feedback |
| `GET /api/runs/{run_id}/interactions/{group_id}` | any | `group_id` = `<persona>-s<step>` | `{group_id, persona, step, sequence[], screenshot_url}`; `404` |

Event fields are listed in [04-data-model.md](04-data-model.md#7-key-json-documents). The last two endpoints have no
screen in the app.

## 10. Findings, review and reports

| Method and path | Role | Body or query | Returns | Errors |
|---|---|---|---|---|
| `GET /api/runs/{run_id}/findings` | any | `min_priority`, `status` | report with review state and screenshot links | 404 no report yet |
| `GET /api/findings` | any | `project_id`, `status`, `band` | findings of the 25 newest done runs | |
| `PATCH /api/runs/{run_id}/findings/{finding_id}/review` | writer | `{status, comment? (1000), reviewer?}` (`reviewer` is ignored: the signed-in person's name is recorded) | `{status, comment, reviewer, reviewer_id, at, history[]}` | 404, 422 rejection without comment |
| `GET /api/runs/{run_id}/metrics` | any | | `{personas, journey_completion_rate, total_findings, by_band, reviewed, finding_acceptance_rate, evidence_backed_pct}` | 404 |
| `GET /api/runs/{run_id}/report` | any | | Markdown. Evidence links open the replay at the caller's `Origin` (or `APP_URL`); without either they are plain text | 404 |
| `GET /api/runs/{run_id}/report.pdf` | any | | PDF (attachment) with a small screenshot under each finding | 404 |
| `GET /api/runs/{run_id}/findings.csv` | any | | CSV (attachment) | 404 |

`status` is `accepted`, `rejected` or `pending`. Percentages in `metrics` are whole numbers from 0 to 100.

One finding:

```json
{"id": "F-001", "key": "product.html|add-button-gives-no-confirmation",
 "title": "'+' button on product page gives no confirmation", "category": "friction",
 "severity": "high", "priority": 72, "priority_band": "high", "severity_rationale": "...",
 "journey": "buy", "page": "product.html", "element": "+", "personas": ["first_time"],
 "detail": "...", "explanation": "...", "suggested_fix": "...", "business_impact_note": "...",
 "model": "gemini-3.5-flash-lite", "agreement": {"seen": 2, "of": 2},
 "verification": {"verdict": "kept", "reason": "...", "step": 3},
 "evidence": [{"persona": "first_time", "step": 3, "url": "product.html",
               "screenshot": "first_time/step_03_after.jpg", "screenshot_url": "/screenshots/...?exp=...&sig=..."}],
 "review_status": "pending", "review_comment": "", "reviewer": null, "reviewed_at": null, "review_history": [],
 "jira": {"key": "SHOP-12", "url": "https://team.atlassian.net/browse/SHOP-12"}}
```

`jira` appears once the finding was exported. A report whose participants were stopped by the run time limit has
`partial` (the reason) and the same text first in `warnings`.

## 11. Issue clusters

| Method and path | Role | Body or query | Returns | Errors |
|---|---|---|---|---|
| `GET /api/runs/{run_id}/issue-clusters` | any | | aggregation with reviewed clusters. Built after every run; a missing one is built here for writers, while a viewer gets `409` | 404, 409, 503 |
| `POST /api/runs/{run_id}/aggregate` | writer | `force` | aggregation summary, `clusters` as a count, `reused` | 409, 503 |
| `GET /api/issue-clusters/{cluster_id}` | any | | cluster, member findings, aggregation info | 404 |
| `PATCH /api/issue-clusters/{cluster_id}/review` | writer | see below | cluster | 400, 404, 422 |
| `GET /api/projects/{project_id}/recurring-issues` | any | | clusters seen in 2 or more of the 20 newest runs | 404 |

Review body: `status` (`pending, accepted, rejected, resolved, verified`), `comment` (required to reject), `title?`,
`remove_findings[]`, `restore_findings[]`. A cluster keeps at least one finding.

Cluster: `{id, run_id, key[], title, members[], pages, categories, personas, frequency {participants, of}, impacts,
priority_score, root_cause_hypothesis, hypothesis_source, recommendation, divergence, accessibility_specific,
review_status, review_history, removed_members?}`.

## 12. Jira

| Method and path | Role | Body | Returns | Errors |
|---|---|---|---|---|
| `GET /api/integrations/jira` | any | | `{configured}` plus settings with masked token | |
| `PUT /api/integrations/jira` | owner | `{base_url (https), email, project_key (A-Z0-9_), issue_type? ("Bug"), api_token?}` | settings | 400 |
| `POST /api/runs/{run_id}/jira` | writer | `{finding_ids[], again?}` (1 to 25, all accepted) | `{results[] {finding_id, ok, key?, url?, error?, already_exported?}, created, already_exported, failed}` | 400, 404 |

`api_token` may be omitted on later saves to keep the stored one. A finding that already has a ticket is skipped
(`already_exported`) unless `again` is true.

## 13. Tester knowledge

| Method and path | Role | Body or query | Returns | Errors |
|---|---|---|---|---|
| `GET /api/projects/{project_id}/knowledge` | any | `q, item_type, status, version, owner` | items, newest change first | 404 |
| `POST /api/projects/{project_id}/knowledge` | writer | item | 201 item | 400, 404 |
| `GET /api/projects/{project_id}/known-issues` | any | `status` | known issues | 404 |
| `GET /api/knowledge/{item_id}` | any | | item | 404 |
| `PATCH /api/knowledge/{item_id}` | writer | change | item | 400, 404 |
| `GET /api/runs/{run_id}/findings/{finding_id}/notes` | any | | items linked to the finding | 404 |
| `POST /api/runs/{run_id}/findings/{finding_id}/notes` | writer | `{title?, content (1-4000)}` | 201 note | 404 |
| `GET /api/projects/{project_id}/search` | any | `q` | up to 100 hits in items and findings | 404 |
| `GET /api/projects/{project_id}/summary` | any | `days` (7, 1 to 90) | `{since, days, runs, findings, status_changes, notes_added, open_work, text}` | 404 |

| Item field | Rules |
|---|---|
| `item_type` | `tester_note, known_issue, fix_note, handoff, verification` |
| `title`, `content` | 1 to 160, ≤4,000 |
| `status` | known issue: `open, in_progress, fixed, verified, wont_fix`; others: `active, archived` |
| `severity` | `critical, high, medium, low` |
| `owner`, `app_version`, `page` | ≤60, ≤40, ≤200 |
| `application_id, environment_id, journey_id` | optional scope |
| `run_id, persona, step, finding_id` | optional links; the run must belong to the project |

Change body: `reason` (required) plus any of `title, content, status, severity, owner, app_version`. Setting
`verified` also needs `verification_run_id` (a run listed in `absent_in`) or `reviewer_confirmed: true`.

## 14. Digital twins

| Method and path | Role | Body or query | Returns | Errors |
|---|---|---|---|---|
| `GET /api/twins` | any | `status` = `active, archived` | twins (presets created on first use) | |
| `POST /api/twins` | writer | `{id?, profile}` | 201 twin | 409 id taken, 422 |
| `POST /api/twins/generate` | writer | `{description}` (10 to 800) | `{draft, model, status}`, not saved | 400 no key, 502 |
| `GET /api/twins/{twin_id}` | any | | twin | 404 |
| `PATCH /api/twins/{twin_id}` | writer | `{profile, change_reason, expected_version}` | twin | 400 unchanged, 409 |
| `POST /api/twins/{twin_id}/status` | writer | `{active, reason?}` | twin | 404 |
| `GET /api/twins/{twin_id}/versions` | any | | versions | 404 |
| `GET /api/twins/{twin_id}/history` | any | `status`, `run_id` | observations with `evidence_urls` | 404 |
| `GET /api/twins/{twin_id}/metrics` | any | | per-run metrics | 404 |
| `POST /api/twins/{twin_id}/observations/{observation_id}/validate` | writer | `{decision: accepted or rejected, reason?, reviewer?}`; reason required to reject | observation | 404, 422 |
| `GET /api/twins/{twin_id}/proposals` | any | | pending and decided proposals | 404 |
| `POST /api/twins/{twin_id}/proposals/{proposal_id}/decision` | writer | `{decision: approved or rejected, reason, reviewer?}` | proposal | 404, 409 |

Profile (total ≤4,000 characters):

```json
{"name": "Keyboard shopper", "description": "", "experience_level": "intermediate",
 "goals": {"primary": "Buy one item quickly", "secondary": [], "success_conditions": []},
 "abilities": {"technical_literacy": "medium", "reading_ability": "medium",
               "accessibility_needs": [], "interaction": ["keyboard"]},
 "tendencies": {"exploration": "low", "reading": "medium", "error_recovery": "medium",
                "patience": 50, "decision_style": ""},
 "browser": {"viewport": {"width": 1100, "height": 750}, "zoom": 1.0, "keyboard_only": true},
 "limits": {"max_steps": 30, "max_same_action": 3},
 "preferences": {}, "constraints": {}}
```

Ranges: `id` 1 to 40 characters; levels `low, medium, high`; `patience` 0 to 100; width 320 to 1920; height 480 to
1200; zoom 1.0 to 3.0; `max_steps` 1 to 60; `max_same_action` 2 to 10.

## 15. Comparison

| Method and path | Role | Returns | Errors |
|---|---|---|---|
| `GET /api/runs/{run_a}/compare/{run_b}` | any | `{run_a, run_b, comparable, warnings[], twins[] {persona, a, b, delta}, findings {only_in_a, only_in_b, in_both}, note}` | 404, 409 not both done |

## 16. Dashboard and analytics

| Method and path | Role | Query | Returns |
|---|---|---|---|
| `GET /api/dashboard` | any | `project_id` | `{projects, twins, runs, findings, pending_findings, pending_observations, highlights, recent_runs, activity, scope, warnings}` |
| `GET /api/analytics` | any | `project_id, journey, version, persona` | `{filters, versions, runs_counted, persona_runs, personas, outcomes, eligible, completion_rate, by_persona, findings, heatmaps, definitions, note}` |

Rates here are fractions from 0 to 1.

## 17. AI providers

| Method and path | Role | Body | Returns | Errors |
|---|---|---|---|---|
| `GET /api/llm` | any | | `{can_store, providers[] {id, name, key_env, key_url, limit_scope, billing, vision, keys[]}, models[], routing {image, text}, routes {image, text}}`; `routes` maps a primary provider id (or `default`) to the lane names in the order tried | |
| `PUT /api/llm/routing` | owner | `{image?, text?}`: a provider id or null | `{image, text}` | 400 provider cannot read screenshots, 422 unknown provider |
| `POST /api/llm/keys` | owner | `{provider: gemini, groq, openai, anthropic or openrouter, api_key (10-300), label? (60)}` | 201 key | 400 no `SECRET_KEY` or 20 keys, 409 duplicate |
| `PATCH /api/llm/keys/{key_id}` | owner | `{enabled?, label?}` | key | 404 |
| `DELETE /api/llm/keys/{key_id}` | owner | | 204 | 404 |
| `POST /api/llm/keys/{key_id}/check` | owner | | `{ok, message, available[], missing[]}` | 404, 409 unreadable |

Key: `{id, source: workspace or server, label, hint, enabled, readable, added_by, created_at, state {requests,
last_used, last_error, invalid, resting[]}}`. Secrets are never returned.
