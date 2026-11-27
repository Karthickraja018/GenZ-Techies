# Behavioural Intelligence Engine (BIE)

Design for persistent digital twins inside the existing FastAPI backend. Implementation progress is
tracked in [STATUS.md](../STATUS.md).

> Digital twins are **simulations**. They are not verified models of real people's psychology.
> The system keeps three things apart: **measured** browser events, **inferred** patterns, and
> **human-validated** observations.

## 1. Existing architecture assessment

### Reused as is
| Component | Use in the BIE |
|---|---|
| Agent loop (`app/agent/agent.py`) | Already records every action, result, URL, error and screenshot |
| LLM gateway (`app/llm`) | Only path to a model; the BIE adds no new calls |
| `Store` interface (local, Supabase) | Extended with twin methods |
| Queue worker and pipeline | One post-run processing step added |
| Persona snapshot in `persona_runs` | Now also carries twin id, version and behavioural context |
| Findings engine and finding reviews | Unchanged |
| `RUN_TOKEN` guard | Protects all new write endpoints |

### Unchanged behaviour
`POST /api/runs` with `personas`, mock runs, the CLI, replay, screenshots, findings, reviews, reports.

### Limitations, discrepancies and risks
| Item | Consequence | Handling |
|---|---|---|
| No persona-run id; the key is `(run_id, persona_id)` | `persona_run_id` from the brief does not exist | Twin id is the persona id; observations store `run_id` + `twin_id` |
| Existing ids are text and times are epoch seconds | UUID and TIMESTAMPTZ would give two conventions | Follow the existing convention |
| No dependency-injection framework | | Services take a `Store` argument; routes read `app.state` |
| No projects, applications or workspaces | Dashboard concepts in the brief have no backend | No tenancy added; "application" is the shop version |
| No persona thinking-time data (step time is browser time, LLM latency is ours) | Hesitation cannot be measured | `hesitation` is **not emitted** |
| `patience` is only prompt text | Changing it does not enforce anything | `limits.max_steps` is the enforced cap; documented in the UI contract |
| Persona timeout includes LLM waiting but reports `abandoned` | Our slowness would become a twin's behaviour | Timeout now reports `error` |
| The mock decider follows a fixed script | Its behaviour is not the twin's | Mock-run observations can be reviewed but never enter context or evolution |
| History can reinforce itself (told it retries, the model retries) | Later runs may confirm earlier ones | Context is labelled as tendency, capped, recorded per run, and can be switched off (`use_history: false`) for a baseline |
| LLM decisions vary between calls | One run proves little | Evolution needs evidence from at least 2 runs |
| Render free plan, 512 MB | | No new processes or heavy libraries |

## 2. Proposed architecture

A logical subsystem, `backend/app/behaviour/`. No new service, no new LLM integration.

| Component | Module | Responsibility |
|---|---|---|
| Digital Twin Registry | `registry.py`, `models.py` | Create and read twins; immutable versions; seed 3 presets |
| Behaviour Memory | `observations.py`, `memory.py` | Extract observations; store; validate; retrieve |
| Behavioural Context Builder | `context.py` | Turn accepted history into a small, capped context |
| Behaviour Metrics Engine | `metrics.py` | Deterministic per-run metrics |
| Twin Evolution Service | `evolution.py` | Propose trait changes; apply only on approval |
| Human Validation | `api/twins.py` | Accept or reject observations and proposals |
| Session comparison | `compare.py` | Compare two runs of the same twins |

## 3. Diagram

```
              Agency user / QA reviewer
                 |            ^
      create twin, start run  | review observations and proposals
                 v            |
  +----------------------- FastAPI ------------------------+
  |  Twin Registry ----> versions                           |
  |       |                                                 |
  |  POST /api/runs: snapshot version + build context <--+  |
  |       |                      Context Builder         |  |
  |       v                                              |  |
  |  Queue worker -> Playwright agent -> LLM gateway     |  |
  |       |               |              (Gemini, Groq)  |  |
  |       v               v                              |  |
  |  Findings engine   steps + screenshots               |  |
  |       |               |                              |  |
  |       |        Observation extractor + Metrics       |  |
  |       |               |  pending                     |  |
  |       |               v                              |  |
  |       |        Behaviour Memory --accepted only------+  |
  |       |               |                                 |
  |       |        Evolution: proposal --approved--> new twin version
  +-------|---------------|---------------------------------+
          v               v
     PostgreSQL (Supabase) or local files; private screenshot bucket
```

## 4. Data flows

1. **Create a twin.** `POST /api/twins` validates the profile; twin and version 1 are written atomically.
2. **Start a run with twins.** `POST /api/runs {"twins": [...]}` validates every id.
3. **Snapshot.** The current version is converted to the runner's persona shape and stored in the run
   request. Later twin versions never change it.
4. **Context.** Built once, at run creation, from accepted observations of earlier LLM runs and stored
   in the snapshot. No database query happens during decisions. If retrieval fails the run proceeds
   without history and records `history_status: "unavailable"`.
5. **Execute.** The decider adds the context to the prompt, current-page patterns first. Schema and page
   validation, pacing and fallback are unchanged.
6. **Capture.** After the run, observations are extracted from recorded events. Personas with outcome
   `error` produce none.
7. **Metrics.** Stored per twin per run.
8. **Findings.** As before.
9. **Validate.** A reviewer accepts or rejects each observation; every decision is kept.
10. **Evolve.** Proposals are computed from accepted evidence; approval creates a new version.
11. **Next run.** Sees the new version and the accepted history.

Processing failure never fails a run; it is logged and the run stays `done`.

## 5. Observations

An **eligible action** is an executed `click`, `type`, `select`, `scroll`, `navigate` or `wait`.
An action is **unsuccessful** if it failed to execute, produced a new error message, or was a click with
no visible change. Its **signature** is (action, page, element name, value).

| Type | Detection | Kind | Confidence |
|---|---|---|---|
| `interaction_failure` | Unsuccessful action; grouped by page, element and cause | measured | 1.0 failed, 0.95 new error, 0.8 no visible change |
| `retry` | Same signature again after an unsuccessful attempt | measured | 0.9 |
| `error_recovery` | After an unsuccessful action, a later successful one changes page, or the goal is reached | inferred | 0.7 |
| `exploration` | Page change to a page outside the journey's `direct_path` | inferred | 0.6 |
| `repeated_navigation` | Arriving again at an already visited page | measured | 0.9 |
| `abandonment` | Outcome `abandoned` or `blocked` | measured | 1.0, or 0.6 if caused by the step cap |
| `hesitation` | **Not emitted**: no reliable timing data | | |

Confidence is a fixed rating of how directly the rule measures the behaviour. It is not a statistical
probability.

Each observation holds: id, twin id and version, run, journey, shop version, decider, type, pattern,
kind, step numbers, page, element, screenshot references, measurement, confidence, validation status and
review history. The id is derived from (run, twin, type, pattern, page, element), so reprocessing cannot
duplicate or reset a reviewed observation.

## 6. Metrics

Computed per persona run from the whole run. A value is `null` when its denominator is zero.

| Metric | Numerator / denominator |
|---|---|
| `retry_frequency` | retries / eligible actions |
| `repeated_action_ratio` | actions whose signature already occurred / eligible actions |
| `exploration_ratio` | page changes leaving the direct path / all page changes |
| `recovery_rate` | unsuccessful actions later recovered from / unsuccessful actions |
| `task_efficiency` | journey `reference_actions` / eligible actions, capped at 1; `null` unless completed |
| `interaction_count` | eligible actions (raw) |
| `abandoned` | true or false, with last action, step and reason |

Runs with outcome `error` have status `excluded` and no values. Metrics are comparable only within the
same journey, shop version and decider.

## 7. Behavioural context

```json
{"runs_considered": 2,
 "patterns": [{"pattern": "interaction_failure:no_visible_change", "page": "product.html",
               "element": "+", "journey": "buy", "runs": 2, "confidence": 0.8,
               "observation_ids": ["obs_..."]}],
 "metrics": {"journey": "buy", "runs": 2, "retry_frequency": 0.05, "recovery_rate": 1.0}}
```

Rules: accepted observations only; LLM runs only; same journey ranked first; at most 8 patterns stored
and 5 sent per decision; metrics averaged only over runs that have an accepted observation. Pending and
rejected observations never appear.

**Guard against history dictating decisions.** In a live test, a twin told it had earlier abandoned at the
`+` button gave up on the second session without clicking it. Two measures followed: the history block says
it is never a reason to skip or give up, and a twin run rejects `report_blocker` on a page where nothing has
been tried in this session (with or without history, so sessions stay comparable). This limits the effect;
it does not remove the influence of history on what the model chooses.

## 8. Evolution

| Evidence (accepted, LLM runs, at least 2 distinct runs) | Proposal |
|---|---|
| `abandonment` not caused by the step cap | `patience` minus 10, floor 5 |
| `abandonment` and `interaction_failure` | `error_recovery` one level lower |
| `exploration` | `exploration` one level higher |
| `error_recovery`, with no accepted abandonment | `error_recovery` one level higher |

Success alone never changes a trait. A proposal shows current and proposed value, supporting observation
ids, an explanation and a confidence (mean evidence confidence x min(1, runs / 3)). Approval creates
version `n+1` only if the twin is still at version `n`, otherwise `409`. Evidence already used by a
decided proposal for that trait is not used again.

## 9. API

Write endpoints need `X-Run-Token` when `RUN_TOKEN` is set. Errors: `400` invalid input, `401` token,
`404` unknown id, `409` conflict, `422` schema, `503` storage unavailable.

| Method and path | Request | Response |
|---|---|---|
| `GET /api/twins` | | list of twins with current profile |
| `POST /api/twins` (token) | `{id?, profile}` | `201` twin |
| `GET /api/twins/{id}` | | twin |
| `PATCH /api/twins/{id}` (token) | `{profile, change_reason, expected_version}` | twin at the new version; `409` if stale |
| `GET /api/twins/{id}/versions` | | versions, oldest first |
| `GET /api/twins/{id}/history?status=&run_id=` | | observations with screenshot URLs |
| `GET /api/twins/{id}/metrics` | | per-run metrics, newest first |
| `POST /api/twins/{id}/observations/{oid}/validate` (token) | `{decision: accepted\|rejected, reason, reviewer}`; reason required to reject | observation |
| `GET /api/twins/{id}/proposals` | | pending and decided proposals |
| `POST /api/twins/{id}/proposals/{pid}/decision` (token) | `{decision: approved\|rejected, reason, reviewer}` | proposal, new version if approved |
| `POST /api/runs` (token) | adds `twins: []`, `use_history: true`; give `personas` or `twins`, not both | unchanged |
| `GET /api/runs/{a}/compare/{b}` | | per-twin metric deltas, finding changes, comparability warnings |

Full schemas: the running server's `/docs`.

## 10. Database

```
digital_twins 1---* twin_versions
      |
      +---* behaviour_observations *---0..1 runs
      +---* twin_metrics           *---1    runs
      +---* twin_proposals
```

Migration: [002_behavioural_intelligence.sql](../backend/supabase/migrations/002_behavioural_intelligence.sql).
Additive and safe to run again; run it after `schema.sql`. `twin_versions` rejects updates and deletes.
`create_twin` and `add_twin_version` are SQL functions, so each is one transaction. Row-level security is
on with no policies. Without Supabase the same data is stored under `runs/_twins/`.

## 11. Testing

| Level | Covers |
|---|---|
| Unit | profiles, versions, immutability, extraction, metrics, zero denominators, context filtering, validation, proposals |
| Integration | real browser and pipeline with a fake LLM: run, observe, validate, second run receives accepted history only |
| Regression | existing 33 tests stay green; runs by `personas` do not touch twin storage |
| Store | Supabase request shapes against a fake transport |
| Performance | database reads per decision, added prompt size, processing time |

Not covered by automated tests: real LLM behaviour with history, and the Supabase REST layer against a
real project.

### Results, 2026-11-28 (Windows, local)

| Check | Result |
|---|---|
| Test suite | 59 passed |
| `schema.sql` + migration on a scratch Postgres (Supabase roles and `storage.buckets` stubbed) | Applied twice; duplicate and stale versions refused; versions unchanged by update and delete; RLS on; `anon` cannot execute `create_twin` |
| History queries during decisions | 0 (context is in the snapshot) |
| Added prompt size | 480 characters, about 120 tokens, per decision with one accepted pattern; capped at 5 patterns |
| Peak memory, mock `buy`, 3 sequential participants | personas 329-331 MB private; twins 318-331 MB private |
| Run duration, same runs | 24 s both |

### Live LLM sessions (Gemini, `buy`, twin `first_time`; observations accepted by a test script)

| Sessions | History | Result |
|---|---|---|
| 1 before the guard | none | tried `+` twice, blocked at step 4 |
| 1 before the guard | 2 patterns | blocked at step 2 **without trying `+`** |
| 2 after the guard | 2 patterns | both tried `+` once, then blocked at step 3 |
| 2 after the guard | disabled | one completed (16 actions), one blocked at step 3 |

The sample is far too small to measure an effect. It shows that accepted history reaches the model and can
change behaviour, and that it **may push the twin to give up sooner**. It does not show that a second
session is more accurate or better. Compare against `use_history: false` before claiming anything.

### Known limitations
- Two reviewers deciding the same proposal at the same instant (one approving, one rejecting) could leave a
  new version with the decision recorded as rejected.
- Rejecting an observation later does not revert a version already approved from it.
- History is read newest first, up to 1000 observations per twin.

## 12. Milestones

M1 to M6 are implemented. M7 is not done.

| # | Milestone | Files | Depends on | Risk | Accepted when |
|---|---|---|---|---|---|
| M1 | Twin registry and storage | `behaviour/{models,registry}.py`, `store/*`, migration, `api/twins.py` | none | SQL untested without a database | Presets seeded; versions immutable; API tests pass |
| M2 | Observations and metrics | `behaviour/{observations,metrics,memory}.py`, `journeys.json`, `agent.py` | M1 | Rules too noisy to review | Each rule and zero denominator tested |
| M3 | Runs with twins and context | `behaviour/context.py`, `pipeline.py`, `deciders.py`, `routes.py`, `run_agent.py` | M2 | Prompt growth | Second run's prompt has accepted history only |
| M4 | Validation and evolution | `behaviour/evolution.py`, `api/twins.py` | M3 | Reinforcement loop | Approval creates a version; stale approval refused |
| M5 | Comparison and backend freeze | `behaviour/compare.py`, docs | M4 | | All tests pass; API frozen for review |
| M6 (built) | React frontend | `frontend/` | M5 and team approval | Scope; no project entities | Sections A to G over the frozen API |
| M7 | Demonstration with 3 twins | script and fallback run | M6, migration applied, LLM quota | Quota (about 46 decisions per `buy` run) | Two sessions shown side by side |
