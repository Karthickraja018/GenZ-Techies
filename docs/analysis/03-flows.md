# Flows

Every main flow at commit `abc4004`. Issue ids such as BUG-03 refer to [06-improvements.md](06-improvements.md).

**Contents:** [Journey](#1-end-to-end-user-journey) · [Sign-up](#2-sign-up-sign-in-and-sign-out) ·
[Authorization](#3-request-authorization) · [Invitations](#4-invitations-and-membership) ·
[Applications](#5-applications-and-custom-journeys) · [Start run](#6-starting-a-run) ·
[Run states](#7-run-lifecycle) · [Pipeline](#8-worker-and-run-pipeline) · [Agent loop](#9-agent-step-loop) ·
[URL safety](#10-target-url-safety) · [LLM routing](#11-llm-request-routing) · [Findings](#12-findings-pipeline) ·
[Replay](#13-replay-and-screenshot-delivery) · [Review](#14-finding-review) · [Exports](#15-reports-and-jira-export) ·
[Clusters](#16-issue-clusters) · [Re-analysis](#17-re-analysis) · [Cancel](#18-cancelling-a-run) ·
[Knowledge](#19-human-knowledge-continuity) · [Twins](#20-digital-twin-lifecycle) ·
[Compare](#21-comparing-two-runs) · [Analytics](#22-dashboard-and-analytics) · [AI keys](#23-ai-provider-keys) ·
[Frontend data](#24-frontend-data-loading) · [Tools](#25-command-line-tools)

## 1. End-to-end user journey

```mermaid
flowchart LR
  a["Sign up or join<br/>a workspace"] --> b["Add an LLM key"]
  b --> c["Create a project"]
  c --> d{"What to test"}
  d -->|"demo shop"| f["Start a run"]
  d -->|"own web app"| e["Register application<br/>and journey"]
  e --> f
  f --> g["Watch progress<br/>and replay"]
  g --> h["Review findings<br/>accept or reject"]
  h --> i["Export report,<br/>CSV, PDF or Jira"]
  h --> j["Track known issues,<br/>notes, handoffs"]
  h --> k["Accept twin<br/>observations"]
  j --> l["Run the next<br/>version"]
  k --> l
  l --> m["Compare runs and<br/>verify fixes"]
```

## 2. Sign-up, sign-in and sign-out

```mermaid
sequenceDiagram
  actor U as User
  participant W as React app
  participant A as API (auth)
  participant S as Store

  U->>W: Create account (email, password, name, invite code or workspace name)
  W->>A: POST /api/auth/register
  A->>S: sign-ups from this address in the last hour
  alt 10 already
    A-->>W: 429
  else first account and BOOTSTRAP_CODE set, code not entered
    A-->>W: 403 setup code needed
  else sign-up closed (an account exists, ALLOW_SIGNUP not 1) and no invite code
    A-->>W: 403
  else email already used
    A-->>W: 409
  else with invite code
    A->>S: find workspace by code hash, claim the invitation (a record that can exist once)
    Note over A: role comes from the invitation
  else without invite code
    Note over A: first account ever takes workspace "default", later ones get a new workspace, role owner
  end
  A->>S: claim the e-mail (unique), save user (scrypt hash), add member (checked update), session (token hash), audit
  A-->>W: token, expiry, user, workspaces
  W->>W: store token in localStorage
  W->>A: GET /api/auth/me
  A-->>W: user, workspaces, current workspace, role

  U->>W: Sign in
  W->>A: POST /api/auth/login
  A->>S: attempt counters
  alt 5 failures for this email from this address in 5 minutes, or 30 from the address, or 60 an hour for the email
    A-->>W: 429 with Retry-After
  else wrong password, or no such email (a dummy hash is checked, so it takes as long)
    A->>S: count the failure
    A-->>W: 401
  else correct
    A->>S: save new session
    A-->>W: token and profile
  end

  U->>W: Sign out
  W->>A: POST /api/auth/logout
  A->>S: delete the session
  Note over A: a password change ends every other session, and the hourly sweep removes expired sessions and counters
```

## 3. Request authorization

```mermaid
flowchart TB
  start["Request to a data endpoint"] --> svc{"RUN_TOKEN set and<br/>X-Run-Token matches?"}
  svc -->|yes| owner0["Principal: service,<br/>owner of default workspace"]
  svc -->|no| bearer{"Bearer token<br/>present?"}
  bearer -->|no| e401["401 sign in required"]
  bearer -->|yes| sess{"Session exists and<br/>not expired?"}
  sess -->|no| e401b["401 session expired"]
  sess -->|yes| mem{"User belongs to<br/>any workspace?"}
  mem -->|no| e403a["403 not a member of any workspace<br/>(me, join and create workspace still work)"]
  mem -->|yes| hdr{"X-Workspace given?"}
  hdr -->|"yes, not a member"| e403b["403"]
  hdr -->|"yes, member"| role["Principal with that role"]
  hdr -->|no| first["Principal with first workspace"]
  owner0 --> gate
  role --> gate
  first --> gate
  gate{"Dependency of the endpoint"}
  gate -->|principal| ok["Allowed"]
  gate -->|writer| w{"role is viewer?"}
  gate -->|owner| o{"role is owner?"}
  w -->|yes| e403c["403"]
  w -->|no| ok
  o -->|no| e403d["403"]
  o -->|yes| ok
  ok --> scope["Handler checks the record's workspace,<br/>otherwise 404"]
```

## 4. Invitations and membership

```mermaid
sequenceDiagram
  actor O as Owner
  actor N as New person
  participant A as API
  participant S as Store

  O->>A: POST /api/workspaces/current/invites (role)
  A->>S: add hashed code to the workspace, valid 7 days, single use
  A-->>O: code, shown once
  O-->>N: sends the code outside the app
  alt new account
    N->>A: POST /api/auth/register with invite_code
  else existing account
    N->>A: POST /api/workspaces/join with {code} in the body
  end
  A->>S: claim the invitation, add member with a checked update (a concurrent edit is retried)
  O->>A: PATCH /api/workspaces/current/members/{id} (role)
  O->>A: DELETE /api/workspaces/current/members/{id}
  Note over A: a workspace must keep at least one owner
```

A person removed from their only workspace can still sign in. `GET /api/auth/me` answers without a workspace and the app
shows "You are not in a workspace", where they can join another with a code or create their own.

## 5. Applications and custom journeys

```mermaid
sequenceDiagram
  actor M as Member
  participant A as API
  participant G as security
  participant T as Target site
  participant S as Store

  M->>A: POST /api/applications (name, environments)
  A->>G: check URL shape (http or https, host, no credentials)
  A->>S: save application
  M->>A: POST .../environments/{env}/check
  A->>G: preflight, each redirect hop must be public
  G->>T: GET start page
  A-->>M: reachable or reason
  M->>A: POST /api/journeys (goal, start path, success rule, test data)
  A->>S: save journey version 1
  M->>A: PATCH /api/journeys/{id} (change_reason, expected_version)
  alt version changed meanwhile
    A-->>M: 409
  else
    A->>S: append next version
  end
```

Built-in journeys (`register`, `buy`) cannot be edited, only duplicated into a registered application. Journeys can be
deactivated; applications can be archived. Neither is deleted.

## 6. Starting a run

```mermaid
sequenceDiagram
  actor M as Member
  participant W as React app
  participant A as POST /api/runs
  participant S as Store
  participant T as Target site

  M->>W: pick project, application, journey, participants
  W->>A: journey, version, twins or personas, ids
  A->>A: validate participants (no duplicates, known)
  A->>S: resolve journey and project, must be active
  A->>A: workspace has a key for roles decide and analyse (its own, or the server's if the operator allows it), else 400
  A->>S: runs waiting or running: 3 in this workspace, 10 on the server, and runs started in 24 hours: 40, else 429
  alt external application
    A->>A: application not archived, journey belongs to it, environment exists
    A->>T: preflight the start page
    T-->>A: status
    Note over A: failure gives 400 and nothing runs
  else demo shop
    A->>A: requested shop version folder exists
  end
  opt digital twins
    A->>S: snapshot current twin versions and accepted history
  end
  A->>S: build project briefing
  A->>S: create run, status queued, with all snapshots
  A->>S: audit run.queued
  A-->>W: 202 run_id
  W->>W: open run page and poll every 2 s
```

## 7. Run lifecycle

```mermaid
stateDiagram-v2
  [*] --> queued : POST /api/runs
  queued --> running : worker claims
  queued --> cancelled : cancel
  running --> analyzing : participants finished
  running --> cancelled : cancel requested
  running --> analyzing : run time limit reached (what was recorded is analysed)
  running --> failed : exception or stale heartbeat
  analyzing --> done : findings saved
  analyzing --> cancelled : cancel requested while findings are written
  analyzing --> failed : no session recorded a step, no analysis possible, or stale heartbeat
  done --> done : reanalyse
  done --> [*]
  failed --> [*]
  cancelled --> [*]
```

A cancel request is checked between actions while participants run and every 2 s while findings are written. Failed and
cancelled runs keep their recorded steps and have no report. A run that hit the time limit finishes as `done`, its
unfinished participants as `error`, and its report says it is partial.

## 8. Worker and run pipeline

```mermaid
sequenceDiagram
  participant Q as Worker
  participant S as Store
  participant P as Pipeline
  participant B as Browser and agent
  participant L as LLM gateway

  loop every 2 s when idle
    Q->>S: fail runs with a heartbeat older than 300 s
    Q->>S: claim_run (oldest queued)
  end
  Q->>P: execute_run
  P->>P: open token ledger, start 30 s heartbeat
  P->>S: load workspace API keys
  opt external site
    P->>P: start the egress proxy for this run
  end
  P->>B: launch Chromium (through the proxy on external sites)
  loop each participant, limited by MAX_CONCURRENT_PERSONAS
    B->>S: cancel requested?
    B->>L: decide next action (repeated per step)
    B->>S: save screenshots and steps as they happen
    B->>S: save participant result, network, console, ground truth
    Note over P,B: a participant that fails outside the agent loop ends as an error, the others go on
  end
  alt cancel requested
    P->>S: status cancelled
  else continue (also after RUN_TIMEOUT_S, with unfinished sessions marked error and the report partial)
    P->>S: status analyzing, summary
    opt twin run
      P->>S: store observations (pending) and metrics
    end
    P->>S: earlier issues of the project
    P->>L: analyse, second opinion, merge, verify (at most ANALYSE_CONCURRENCY calls at once)
    P->>S: link findings to known issues
    P->>S: save report
    P->>L: group into clusters
    P->>S: status done, finding count
  end
  Note over P,S: any exception sets status failed with the message, a cancel while analysing sets cancelled
  P->>S: save token usage and screen notes
```

## 9. Agent step loop

```mermaid
flowchart TB
  init["New browser context<br/>zoomed layout viewport, keyboard mode, URL guard, service workers off"] --> go["Open start page"]
  go --> off0{"On another host?"}
  off0 -->|yes| ab0["abandoned: left the tested site"]
  off0 -->|no| loop
  loop{"Step limit<br/>reached?"}
  loop -->|yes| ab["abandoned: step limit"]
  loop -->|no| stop{"Cancelled or<br/>time limit?"}
  stop -->|yes| err["error"]
  stop -->|no| goal0{"Goal already<br/>reached?"}
  goal0 -->|yes| done["completed"]
  goal0 -->|no| obs["Observe page (controls, frames, shadow DOM),<br/>on a page seen for the first time: axe and a Tab walk as evidence,<br/>take screenshot (twice if it times out, else go on without)"]
  obs --> dec["Model decides one action<br/>image only if new page, visible error<br/>or last click did nothing"]
  dec --> valid{"Valid reply?"}
  valid -->|"budget spent"| err
  valid -->|no| bad{"3rd failure<br/>in a row?"}
  bad -->|yes| err
  bad -->|no| loop
  valid -->|"report_blocker"| blocked["blocked"]
  valid -->|"finish"| fin{"Goal really<br/>reached?"}
  fin -->|yes| done
  fin -->|"no, 2nd time"| blocked
  fin -->|"no, 1st time"| loop
  valid -->|"page action"| stale{"Page changed while<br/>deciding?"}
  stale -->|yes| skip["Record as stale"] --> loop
  stale -->|no| exec["Execute, time it, watch for visible feedback.<br/>Keyboard-only: press Tab until the control has focus<br/>(fails if it is unreachable or focus gets stuck), then use keys"]
  exec --> left{"On another host?"}
  left -->|yes| ab3["abandoned: left the tested site"]
  left -->|no| verify["Observe again: URL, new errors,<br/>no visible change, after screenshot"]
  verify --> goal1{"Goal reached?"}
  goal1 -->|yes| done
  goal1 -->|no| same{"Same action repeated<br/>to the limit?"}
  same -->|yes| ab2["abandoned: no progress"]
  same -->|no| loop
```

A failed screenshot is tried twice and then skipped (the step has no picture); any other unhandled browser, site or
storage exception ends the participant with `error`. A digital twin may not report a blocker on a page where it has not
tried anything.

## 10. Target URL safety

```mermaid
flowchart LR
  save["Save application"] --> shape["Syntax check<br/>no DNS lookup"]
  queue["Queue run or<br/>check environment"] --> pre["Preflight: up to 6 hops,<br/>each resolved and must be public"]
  browse["During the run"] --> proxy["Egress proxy: every connection of the browser<br/>(pages, redirects, scripts, fetch, WebSocket, https tunnels)"]
  proxy --> res["Resolve the host itself"]
  res -->|"every address public"| conn["Connect to the checked address"]
  res -->|"any address private"| abort["403 and record"]
  browse --> route["Route handler: schemes, first-hop check"]
  browse --> site["After each action: still on the tested site?<br/>no: the session ends"]
```

The proxy replaced a route handler that Playwright does not call for redirects or WebSockets (SEC-01). The proxy is
off only when `ALLOW_PRIVATE_TARGETS=1` (a local demo).

## 11. LLM request routing

```mermaid
flowchart TB
  req["complete(role, schema, prompt, images, check)"] --> lanes["Lanes of the role that have a key<br/>avoided lanes last"]
  lanes --> fit["Fit per lane: cap images, drop images<br/>until within budget, skip if impossible"]
  fit --> any{"Any lane and key<br/>with fewer than 2 failures?"}
  any -->|no| fail["LLMError"]
  any -->|yes| pick["First preferred lane free within 10 s,<br/>else the one free soonest"]
  pick --> wait{"Must wait?"}
  wait -->|"beyond 120 s deadline"| fail
  wait -->|"within deadline"| sleep["Sleep"] --> any
  wait -->|no| invoke["Call provider"]
  invoke --> perr{"Provider error?"}
  perr -->|"invalid key"| k1["Rest key on all lanes of the provider"] --> any
  perr -->|"429 or 403"| k2["Rest key on this lane"] --> any
  perr -->|"other"| k3["Rest lane for all keys"] --> any
  perr -->|no| rec["Record usage, calibrate estimate"]
  rec --> val{"JSON, schema and<br/>check pass?"}
  val -->|no| fb["Add rejection reason to the<br/>prompt for this lane"] --> any
  val -->|yes| out["Return parsed object and metadata"]
```

## 12. Findings pipeline

```mermaid
flowchart TB
  ev["Participant results<br/>events, network, console, ground truth"] --> dig["Digest per participant<br/>repeats collapsed, requests grouped"]
  dig --> an["Analyse: one call per participant (at most 2 calls at once)<br/>up to 2 screenshots"]
  earlier["Earlier and known issues<br/>of the project"] --> an
  an --> chk{"Cited steps exist?"}
  chk -->|no| an
  chk -->|yes| cand["Candidate findings"]
  an -->|"all sessions fail"| runfail["Run fails"]
  cand --> second{"Budget below 85 %<br/>and samples above 1?"}
  second -->|yes| an2["Second analysis,<br/>another model preferred"] --> merge
  second -->|no| merge["Merge same problems<br/>one text-model call"]
  merge -->|"merge fails"| first["Keep first analyses unmerged,<br/>add warning"]
  merge --> verify{"Vision model available<br/>and budget below 85 %?"}
  first --> verify
  verify -->|yes| v["Check against each participant's screenshot<br/>keep, revise or drop"]
  verify -->|no| rank
  v --> disc["Unsupported findings listed<br/>as discarded"]
  v --> rank["Sort by priority and agreement,<br/>assign F-001, F-002, ..."]
  rank --> link["Link known issues and<br/>earlier rejections"]
  link --> save["Save report"] --> agg["Build clusters"]
```

Priority bands: 80 and above critical, 60 high, 40 medium, otherwise low.

## 13. Replay and screenshot delivery

```mermaid
sequenceDiagram
  participant W as Replay screen
  participant A as API
  participant S as Store

  W->>A: GET /api/runs/{id}/replay (every 2 s while active)
  A->>S: participant results and steps
  A-->>W: timeline with signed screenshot URLs
  W->>A: GET /screenshots/{run}/{persona}/{name}?exp&sig
  alt signature valid and not expired
    A->>S: read image
  else
    A->>A: require normal sign-in and run ownership
  end
  A-->>W: image/jpeg, cached privately for 1 hour
  W->>A: GET /api/runs/{id}/network-events?persona&step
  A-->>W: requests, responses, failures of that step
```

Replay never runs the browser or a model again.

## 14. Finding review

```mermaid
stateDiagram-v2
  [*] --> pending
  pending --> accepted : accept
  pending --> rejected : reject with reason
  accepted --> rejected : reject with reason
  rejected --> accepted : accept
  accepted --> pending : reset
  rejected --> pending : reset
```

`PATCH /api/runs/{id}/findings/{fid}/review` appends to the finding's history; nothing is overwritten. The report
document is not modified: reviews are applied when it is read. Accepted findings can be exported to Jira; rejected
ones are carried into later briefings of the same project and journey with the reviewer's reason.

## 15. Reports and Jira export

```mermaid
flowchart LR
  rep["Report and reviews"] --> md["Markdown<br/>GET /report"]
  rep --> csv["CSV<br/>GET /findings.csv"]
  md -->|"links open the replay at the caller's origin"| link["Evidence links"]
  md --> html["HTML, escaped, with a small screenshot per finding"] --> pdf["PDF printed by Chromium<br/>GET /report.pdf, one export at a time"]
  rep --> pick["Pick accepted findings"] --> jira["POST /api/runs/{id}/jira<br/>one issue each, skipping those that have one"]
```

```mermaid
sequenceDiagram
  actor O as Owner
  actor M as Member
  participant A as API
  participant J as Jira

  O->>A: PUT /api/integrations/jira (site, email, project, token)
  A->>A: https and public address required, token encrypted
  M->>A: POST /api/runs/{id}/jira (up to 25 finding ids)
  A->>A: Jira connected, all findings accepted
  A->>A: findings that already have a ticket are skipped (unless again is true)
  loop each remaining finding
    A->>J: POST /rest/api/3/issue
    J-->>A: key or error
    A->>A: remember the key (jira_ticket record)
  end
  A-->>M: result per finding
```

Each created ticket key is stored on its finding and shown in the findings list, so exporting again creates no duplicates.

## 16. Issue clusters

```mermaid
sequenceDiagram
  actor M as Member
  participant A as API
  participant G as aggregate
  participant L as LLM (write)
  participant S as Store

  Note over G,S: also run automatically at the end of every run
  M->>A: GET /api/runs/{id}/issue-clusters
  A->>S: aggregation record
  opt missing
    A->>G: build
  end
  M->>A: POST /api/runs/{id}/aggregate
  A->>G: aggregate
  alt input fingerprint unchanged
    G-->>A: stored result, no model call
  else
    G->>L: group findings by root cause
    L-->>G: every finding in exactly one cluster
    G->>S: save clusters
  end
  M->>A: PATCH /api/issue-clusters/{cid}/review
  A->>S: cluster_review (status, title, removed members, history)
```

Cluster review statuses: `pending`, `accepted`, `rejected`, `resolved`, `verified` (no screen button sets
`verified`). Member findings keep their own reviews. Recurring issues are clusters of different runs that share a
finding key.

## 17. Re-analysis

`POST /api/runs/{id}/reanalyse` (the "Analyse again" button on the run page): allowed for a `done` run with **no**
reviews and no analysis already running. It answers `202` at once and a background job reloads the stored evidence,
runs the findings pipeline with a new ledger of kind `reanalysis`, replaces the report, rebuilds clusters and updates
the finding count. No browser starts. `GET /api/runs/{id}/reanalysis` reports `running`, `done` or `failed`; a job
that shows no result after 15 minutes (the server restarted) is reported as failed. Known-issue links of the run are
replaced, not added to.

## 18. Cancelling a run

```mermaid
flowchart TB
  c["POST /api/runs/{id}/cancel"] --> s{"Status"}
  s -->|queued| q["cancelled at once"]
  s -->|running| r["set cancel_requested"]
  r --> a["Agent checks before each step<br/>and before each participant"] --> end1["Run ends cancelled,<br/>evidence kept, no report"]
  s -->|analyzing| z["flag set; the analysis is stopped<br/>within 2 s: run ends cancelled"] --> end1
  s -->|"done, failed, cancelled"| e["409"]
```

On Supabase this needs migration `005_cancel_requested.sql`.

## 19. Human knowledge continuity

```mermaid
sequenceDiagram
  actor T1 as Tester, day 1
  actor T2 as Tester, day 2
  participant A as API
  participant S as Store
  participant P as Pipeline

  T1->>A: review findings, add notes, known issues, handoff
  A->>S: knowledge records with source and author
  T2->>A: GET project summary and search
  T2->>A: POST /api/runs (same project)
  A->>S: briefing: handoffs, open issues, rejections, notes (max 10)
  A->>S: briefing frozen in the run
  A->>P: queued run
  P->>P: briefing goes into every decision prompt as possibly outdated
  P->>S: earlier issues offered to the analysis as E1, E2, ...
  P->>S: matching finding keys add evidence to the known issue
  P->>S: an issue not seen is added to "not observed in" only if this run did the same journey of the same application, a participant reached the issue's page, and no session failed or went unanalysed
  T2->>A: PATCH known issue to verified (run from that list, or own confirmation)
```

A second analysis of the same run replaces its entries on an issue instead of adding to them, and an old "not observed"
entry goes if the new report finds the issue.

```mermaid
stateDiagram-v2
  [*] --> open
  open --> in_progress
  in_progress --> fixed
  open --> wont_fix
  fixed --> verified : absent-in run or confirmation
  fixed --> open : seen again, reviewer decides
  verified --> [*]
```

The diagram shows the intended path. The API allows any change between the five states, with a reason, except that
`verified` needs evidence and a new issue cannot start there.

## 20. Digital twin lifecycle

```mermaid
flowchart TB
  preset["3 preset twins per workspace"] --> twin
  draft["Draft from description<br/>(model, not saved)"] --> create["Create or duplicate"] --> twin["Twin, version N"]
  twin -->|"edit with reason"| twin
  twin --> snap["Run start: freeze version<br/>and accepted history"]
  snap --> sess["Session in the browser"]
  sess --> obs["Rule-based observations (pending)<br/>and metrics"]
  obs --> val{"Human validates"}
  val -->|reject| rej["Kept, never used"]
  val -->|accept| acc["Accepted history"]
  acc -->|"next run, if use_history"| snap
  acc --> prop{"2 or more runs support<br/>a trait change?"}
  prop -->|yes| p["Proposal"]
  p -->|approve| ver["New version N+1"] --> twin
  p -->|reject| closed["Evidence marked as used"]
```

| Observation | Trigger | Kind | Rating |
|---|---|---|---|
| `interaction_failure` | action failed, new error, or click with no visible change | measured | 1.0, 0.95, 0.8 |
| `retry` | same action again after it failed | measured | 0.9 |
| `error_recovery` | later progress after a failure | inferred | 0.7 |
| `exploration` | moved to a page outside the direct path | inferred | 0.6 |
| `repeated_navigation` | returned to a visited page | measured | 0.9 |
| `abandonment` | outcome abandoned or blocked | measured | 1.0 (step cap 0.6) |

| Trait proposal | Rule (accepted evidence only) |
|---|---|
| patience minus 10 (floor 5) | gave up in 2 or more runs (step-limit endings excluded) |
| error recovery down one level | failure and giving up in the same session, 2 or more runs |
| error recovery up one level | no abandonment and recoveries in 2 or more runs |
| exploration up one level | left the direct path in 2 or more runs |

Metrics per run: retry frequency, repeated-action ratio, exploration ratio, recovery rate, task efficiency,
interaction count, abandonment. Unmeasurable values are null, never zero.

## 21. Comparing two runs

`GET /api/runs/{a}/compare/{b}` (both `done`, same workspace):

1. Warn when journey, version, target, journey definition version, twin version or participant set differ.
2. For shared participants show outcomes, twin metrics and deltas, history applied.
3. Split findings by key into only in A, only in B, and in both.

Matching findings across runs relies on the model reusing an earlier issue's key, so "only in A or B" can include the
same problem worded differently.

## 22. Dashboard and analytics

| View | Reads | Shows |
|---|---|---|
| Dashboard | up to 1,000 runs, reports of the 25 newest done runs, all twins with observations and versions, projects | counts, outcome and finding totals, review queues, recent runs, activity |
| Analytics | up to 50 newest matching done runs and their evidence | completion rate (errors excluded), per-participant table, finding distribution, abandonment heatmap by last page |

Both are computed on each request; nothing is pre-aggregated.

## 23. AI provider keys

```mermaid
sequenceDiagram
  actor O as Owner
  participant A as API
  participant P as Provider
  participant S as Store

  O->>A: POST /api/llm/keys (provider, key, label)
  A->>A: SECRET_KEY set, at most 10, not a duplicate
  A->>S: store encrypted key and masked hint
  O->>A: POST /api/llm/keys/{id}/check
  A->>P: list models (no generation quota)
  A-->>O: accepted, available and missing models
  O->>A: PATCH enabled or label, DELETE
```

During work the gateway tries workspace keys in the order added, then the server key, per model.

## 24. Frontend data loading

```mermaid
flowchart LR
  page["Page"] --> use["useApi(path)"]
  use --> cache{"Cached answer?"}
  cache -->|yes| show["Show at once"]
  use --> load["load(): share in-flight request"]
  load --> send["send(): token, workspace,<br/>90 s timeout"]
  send -->|ok| upd["Update cache and page"]
  send -->|401| out["Clear token, show sign-in"]
  send -->|other error| msg["Message and retry button"]
  upd --> poll{"pollWhile true?"}
  poll -->|yes| wait["2 s"] --> load
  write["Any POST, PATCH, PUT, DELETE"] --> forget["Clear whole cache"]
```

## 25. Command-line tools

| Tool | Flow |
|---|---|
| [run_agent.py](../../backend/run_agent.py) | Serves the demo shop on a free port, creates a run already `running` (so no server claims it), executes the pipeline, prints findings |
| [eval/eval_findings.py](../../backend/eval/eval_findings.py) | Runs v1 and v2 or loads stored runs; a model matches findings to the 11 planted problems; prints recall, match share, agreement, tokens |
| [record_demo.py](../../backend/record_demo.py) | Drives the real UI with Playwright and records a captioned demo video |
