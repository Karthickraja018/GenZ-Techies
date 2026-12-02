# Feature implementation matrix

Status against [the specification](./personapilot_feature_specification_v2.md) on 2026-11-28, from a local Windows
run of `python -m pytest -q tests` in `backend/` (see [STATUS.md](../STATUS.md) for the count) with a **fake model** standing in for the LLM (the mock decider was removed on 2026-12-01).
Nothing here was verified with a real LLM, a real Supabase project, a real Jira site or a deployed server.

`EXISTS` built and covered by a test. `PARTIAL` some acceptance criteria unmet or untested. `MISSING` no code.
`DEFERRED` left out on purpose.

Test files (in `backend/tests/`): **A** `test_agent`, **P** `test_api`, **B** `test_behaviour`, **T** `test_twins_flow`,
**L** `test_llm`, **S** `test_store`, **N** `test_product`, **X** `test_platform`, **E** `test_frontend_e2e` (the built
React app in a browser).

## Mandatory demo

| ID | Status | Tests | Note |
|---|---|---|---|
| HACK-01 Three personas, one journey | PARTIAL | P, N, X, E | Fake model only. On v1 `buy` the impatient persona stops at its step cap; on v2 all three complete. No real-LLM run in this round |
| HACK-02 Step replay | EXISTS | P, X, E | |
| HACK-03 Usability and accessibility findings | EXISTS | A, N, X | Includes real Tab-key walk, reflow, error association, network rules |
| HACK-04 Prioritized report | EXISTS | P, X, E | Markdown, PDF, CSV |
| HACK-05 Human review | EXISTS | P, N, X, E | |
| Bonus: before/after comparison | EXISTS | N, X, E | |
| Bonus: abandonment heatmap | EXISTS | N, E | |
| Bonus: Jira export | PARTIAL | X | Tested against a simulated Jira API only |

## M01 Dashboard

| ID | Status | Tests | Note |
|---|---|---|---|
| DASH-01 to DASH-09 | EXISTS | N, X, E | Scoped to the signed-in workspace. Finding totals cover the 25 newest finished runs (stated on screen) |

## M02 Workspaces, projects, applications

| ID | Status | Tests | Note |
|---|---|---|---|
| PROJ-01 Workspace | EXISTS | X, E | Accounts, roles (owner, member, viewer), invitations, isolation tests |
| PROJ-02 to PROJ-04, PROJ-09 | EXISTS | N, X, E | |
| PROJ-05 Register application, PROJ-06 Environments | EXISTS | X, E | URL rules enforced; no secrets accepted or stored |
| PROJ-07 Application version | EXISTS | X, E | Free-text build label stored in every run |
| PROJ-08 Journey association | EXISTS | X | Journey must belong to the chosen application |
| PROJ-10 Availability check | EXISTS | X, E | Manual check and automatic preflight before queueing |

## M03 Digital twins

| ID | Status | Tests | Note |
|---|---|---|---|
| TWIN-01 to TWIN-14 | EXISTS | B, T, P, N, X, E | TWIN-06 archive/activate added; TWIN-11 viewport and keyboard-only lack a dedicated assertion |
| TWIN-15 Generation | PARTIAL | X, E | Tested with a fake LLM and the no-key path; never run against a real model |

## M04 Behavioural intelligence

| ID | Status | Tests | Note |
|---|---|---|---|
| BI-01 to BI-11, BI-13, BI-14, BI-16 | EXISTS | B, T, P | |
| BI-12 Timeline | PARTIAL | E | Chronological list per twin, not a timeline chart |
| BI-15 Isolation | EXISTS | X | Twins, observations and metrics follow workspace scoping |

## M05 Journeys

| ID | Status | Tests | Note |
|---|---|---|---|
| JOUR-01 to JOUR-10 | EXISTS | X, E | Custom journeys: versioned, duplicated, (de)activated; success = URL + optional text + optional selector |

## M06 Execution

| ID | Status | Tests | Note |
|---|---|---|---|
| EXEC-01 to EXEC-14 | EXISTS | A, P, X, E | EXEC-12 cancellation tested queued and mid-run |
| EXEC-15 LLM budget | PARTIAL | E | Upper-bound estimate on screen; no live quota check |

## M07 Replay

| ID | Status | Tests | Note |
|---|---|---|---|
| REPLAY-01 to REPLAY-12 | EXISTS | P, X, E | REPLAY-12: signed links or sign-in; other workspaces get 404 |

## M08 UX and accessibility analysis

| ID | Status | Tests | Note |
|---|---|---|---|
| UX-02 to UX-10 | EXISTS | A, N, X | UX-06/07 are twin observations rather than findings |
| UX-01 Labels | PARTIAL | | LLM judgement only, labelled as inference; needs a real LLM |
| A11Y-01 to A11Y-10 | EXISTS | N, X | Axe and a Tab walk run once per page as recorded evidence for the analysis (`A11Y_EVIDENCE`); they never create findings themselves. Keyboard-only participants reach controls with real Tab presses |

## M09 Findings and review

| ID | Status | Tests | Note |
|---|---|---|---|
| FIND-01 to FIND-11 | EXISTS | P, N, X, E | FIND-10 across personas in a run (findings) and across runs (known issues, clusters) |
| FIND-12 Resolution, FIND-13 Verification | EXISTS | X, E | Through the known-issue register: fixed is a claim, verified needs an absent-in run or explicit confirmation |

## M10 Analytics

| ID | Status | Tests | Note |
|---|---|---|---|
| AN-01 to AN-07, AN-09, HEAT-01 to HEAT-04 | EXISTS | N, X, E | AN-09 warns on journey, mode, version, target, journey version and twin version |
| AN-08 Trends, AN-10 History | PARTIAL | | Per-run tables; no trend chart |

## M11 Reports

| ID | Status | Tests | Note |
|---|---|---|---|
| REPORT-01 to REPORT-11, REPORT-13 | EXISTS | P, N, X, E | PDF printed by headless Chromium |
| REPORT-12 Jira | PARTIAL | X | Simulated Jira API only |

## M12 Settings and security

| ID | Status | Tests | Note |
|---|---|---|---|
| SET-01 to SET-08, SET-10 | EXISTS | X, E | Audit log records actor, action, record, detail; never secrets |
| SET-09 Integrations | EXISTS | X, E | Jira token encrypted at rest, masked in responses |

## M13 Human tester knowledge

| ID | Status | Tests | Note |
|---|---|---|---|
| HUMAN-01 to HUMAN-15 | EXISTS | X, E | Day-1 / Day-2 scenario tested end to end with a fake model; the briefing reaching the LLM prompt is tested with a fake LLM |

## M14 Network and invisible failures

| ID | Status | Tests | Note |
|---|---|---|---|
| NET-01 to NET-18 | EXISTS | X, E | Repeated submit confirmed by the demo backend's order count (v1: 2 orders; v2: 1). Correlation is by timing and the active action; requests between steps are marked uncertain |

## M15 Cross-persona aggregation

| ID | Status | Tests | Note |
|---|---|---|---|
| AGG-01 to AGG-14 | EXISTS | X, E | LLM text only for mixed clusters, one call per aggregation, none for unchanged input |
| AGG-15 Cross-campaign | PARTIAL | X | Recurring clusters per project and journey; no merged cross-run cluster review |

## Demo application

| ID | Status | Note |
|---|---|---|
| DEMO-01 to DEMO-07, 15.8 delayed submit | EXISTS | v1 planted, v2 fixed; detection asserted in N and X. DEMO-01 (unclear label) detection needs the LLM |

## Non-functional

| ID | Status | Note |
|---|---|---|
| NFR-01, 02, 05, 07, 09, 10, 12 | EXISTS | NFR-10: one deliberate change, reads now need sign-in (decision 49) |
| NFR-03 Persistence | PARTIAL | Supabase request shapes tested; migrations 003/004 not applied to a real project |
| NFR-04 Resources, NFR-11 Performance | PARTIAL | Not measured on Render or Supabase; scans and keyboard walks add time per page |
| NFR-06 Security | EXISTS | Auth, roles, isolation, signed links, URL guard, redaction, encrypted tokens tested locally. Not penetration-tested |
| NFR-08 Observability | PARTIAL | Logs and audit log; no metrics |
