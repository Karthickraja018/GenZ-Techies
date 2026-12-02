# Data model and ER diagrams

Commit `abc4004`. Sources: [schema.sql](../../backend/supabase/schema.sql),
[migrations](../../backend/supabase/migrations/), [store/](../../backend/app/store/) and the code that builds each
document. All times are Unix epoch seconds unless noted (step and network times are milliseconds).

## 1. How data is organised

| Level | Where | Integrity |
|---|---|---|
| 10 relational tables | Supabase Postgres | Primary keys, some foreign keys, check constraints, one immutability trigger |
| Generic document table `records(kind, id, data)` | Supabase Postgres | Primary key, a JSON containment index and a per-workspace index (migration 006). 19 kinds; relationships enforced by application code |
| Screenshots | Storage bucket `screenshots` | Path convention `{run_id}/{persona_id}/{name}.jpg` |
| Local mode | Files under `backend/runs/` | Single process only |

Row-level security is enabled on every table with no policies, so only the backend's service key can access data.

## 2. Physical ER diagram (Supabase)

Solid lines are real foreign keys.

```mermaid
erDiagram
  runs ||--o{ persona_runs : "run_id, cascade"
  runs ||--o{ steps : "run_id, cascade"
  runs ||--o| reports : "run_id, cascade"
  runs ||--o{ reviews : "run_id, cascade"
  runs |o--o{ behaviour_observations : "run_id, set null"
  runs ||--o{ twin_metrics : "run_id, cascade"
  digital_twins ||--|{ twin_versions : "twin_id"
  digital_twins ||--o{ behaviour_observations : "twin_id"
  digital_twins ||--o{ twin_metrics : "twin_id"
  digital_twins ||--o{ twin_proposals : "twin_id"

  runs {
    text id PK
    text status "queued running analyzing done failed cancelled"
    jsonb request
    jsonb summary
    int finding_count
    text error
    float8 created_at
    text claimed_by
    float8 heartbeat_at
    float8 finished_at
    boolean cancel_requested "migration 005"
  }
  persona_runs {
    text run_id PK,FK
    text persona_id PK
    jsonb data
  }
  steps {
    text run_id PK,FK
    text persona_id PK
    int step PK
    jsonb data
  }
  reports {
    text run_id PK,FK
    jsonb data
  }
  reviews {
    text run_id PK,FK
    text finding_id PK
    jsonb data
  }
  digital_twins {
    text id PK
    int current_version
    jsonb data
    float8 created_at
    float8 updated_at
  }
  twin_versions {
    text twin_id PK,FK
    int version PK
    jsonb data "immutable by trigger"
    float8 created_at
  }
  behaviour_observations {
    text id PK
    text twin_id FK
    text run_id FK
    text observation_type
    text validation_status "pending accepted rejected"
    jsonb data
    float8 created_at
  }
  twin_metrics {
    text twin_id PK,FK
    text run_id PK,FK
    jsonb data
    float8 created_at
  }
  twin_proposals {
    text id PK
    text twin_id FK
    text status "approved rejected"
    jsonb data
  }
  records {
    text kind PK
    text id PK
    jsonb data
    float8 created_at
  }
```

`steps` has no foreign key to `persona_runs`; both reference `runs`. `records` has no foreign keys.

### Indexes, functions and triggers

| Object | Definition |
|---|---|
| `runs_status_created` | `runs(status, created_at)` |
| `observations_twin`, `observations_run` | `behaviour_observations(twin_id, validation_status, created_at desc)`, `(run_id)` |
| `proposals_twin` | `twin_proposals(twin_id)` |
| `records_kind_created`, `records_kind_id` | `records(kind, created_at)`, `(kind, id)` (the second duplicates the primary key) |
| `records_data_gin`, `records_kind_workspace` | `records using gin (data jsonb_path_ops)`, `records(kind, (data->>'workspace_id'))`: serve JSON containment and per-workspace filters (migration 006) |
| `runs_workspace_created`, `runs_project_created` | `runs((request->>'workspace_id'), created_at desc)`, `((request->>'project_id'), created_at desc)` (migration 006) |
| `claim_run(worker)` | Atomically moves the oldest queued run to `running` |
| `create_twin(p_twin, p_version)` | Inserts twin and version 1 in one transaction |
| `add_twin_version(id, expected, version)` | Appends a version only if the twin is still at `expected` |
| `twin_versions_immutable` | Rejects update and delete on versions |

Apply order: `schema.sql`, `002`, `003`, `004`, `005`, `006`. There is no migration runner or version table; instead
`GET /api/status` (`store_health.missing`) and the start-up log name a migration that is missing (it probes for the
tables and the `cancel_requested` column).

## 3. Logical ER: accounts, workspaces and targets

Dashed lines are relationships maintained only by application code.

```mermaid
erDiagram
  USER ||..o{ SESSION : "signs in"
  USER ||..|{ MEMBERSHIP : "has"
  WORKSPACE ||..|{ MEMBERSHIP : "embeds"
  WORKSPACE ||..o{ INVITE : "embeds"
  WORKSPACE ||..o{ PROJECT : "owns"
  WORKSPACE ||..o{ APPLICATION : "owns"
  WORKSPACE ||..o{ LLM_KEY : "owns"
  WORKSPACE ||..o| INTEGRATION : "Jira"
  WORKSPACE ||..o{ AUDIT : "logs"
  PROJECT |o..o{ APPLICATION : "groups"
  APPLICATION ||..|{ ENVIRONMENT : "embeds"
  APPLICATION ||..o{ JOURNEY : "has"
  JOURNEY ||..|{ JOURNEY_VERSION : "embeds"

  USER {
    string id PK "usr_"
    string email "unique only by code"
    string name
    string password "scrypt, salt and hash"
  }
  SESSION {
    string id PK "hash of token"
    string user_id FK
    float expires_at
  }
  WORKSPACE {
    string id PK "default or ws_"
    string name
  }
  MEMBERSHIP {
    string user_id FK
    string role "viewer member owner"
    float joined_at
  }
  INVITE {
    string id PK "hash of code"
    string role
    float expires_at
    string created_by
  }
  PROJECT {
    string id PK "prj_"
    string workspace_id FK
    string name "unique per workspace by code"
    string description
    string client_label
    boolean archived
  }
  APPLICATION {
    string id PK "app_"
    string workspace_id FK
    string project_id FK
    string name
    boolean archived
  }
  ENVIRONMENT {
    string id PK "from name"
    string name
    string base_url
  }
  JOURNEY {
    string id PK "jrn_"
    string application_id FK
    string workspace_id FK
    boolean active
    int current_version
  }
  JOURNEY_VERSION {
    int version PK
    string name
    string goal
    string start_path
    json success
    json test_data
    int max_steps
    string change_reason
  }
  LLM_KEY {
    string id PK "llmkey_"
    string workspace_id FK
    string provider "gemini groq"
    string secret_enc
    string hint
    boolean enabled
  }
  INTEGRATION {
    string id PK "workspace id plus -jira"
    string base_url
    string email
    string project_key
    string token_enc
  }
  AUDIT {
    string id PK "evt_"
    string workspace_id FK
    json actor
    string action
    string resource
    string detail
  }
```

## 4. Logical ER: runs, evidence, findings and knowledge

```mermaid
erDiagram
  WORKSPACE ||..o{ RUN : "request.workspace_id"
  PROJECT |o..o{ RUN : "request.project_id"
  APPLICATION |o..o{ RUN : "request.application_id"
  JOURNEY ||..o{ RUN : "snapshot"
  RUN ||..|{ PERSONA_RUN : "participants"
  PERSONA_RUN ||..o{ STEP : "events"
  PERSONA_RUN ||..o{ NETWORK_EVENT : "embeds"
  PERSONA_RUN ||..o{ CONSOLE_MESSAGE : "embeds"
  STEP ||..o{ SCREENSHOT : "before and after"
  RUN ||..o| REPORT : "has"
  REPORT ||..o{ FINDING : "embeds"
  FINDING |o..o| REVIEW : "latest plus history"
  FINDING ||..|{ EVIDENCE : "cites"
  EVIDENCE }o..|| STEP : "points to"
  RUN ||..o| AGGREGATION : "id equals run id"
  AGGREGATION ||..o{ CLUSTER : "embeds"
  CLUSTER }|..o{ FINDING : "members"
  CLUSTER |o..o| CLUSTER_REVIEW : "same id"
  RUN ||..o| LLM_USAGE : "id equals run id"
  PROJECT ||..o{ KNOWLEDGE : "scopes"
  KNOWLEDGE }o..o{ FINDING : "evidence"
  KNOWLEDGE }o..o{ RUN : "absent_in"

  RUN {
    string id PK "time journey version random"
    string status
    json request "frozen snapshot"
    json summary
    int finding_count
  }
  PERSONA_RUN {
    string persona PK
    json snapshot
    string outcome "completed abandoned blocked error"
    string reason
    int steps
    float duration_s
    json capture
    json ground_truth
  }
  STEP {
    int step PK
    string url
    string action
    string target_name
    string result
    float confidence
    int feedback_ms
  }
  NETWORK_EVENT {
    string id PK
    string type "request response request_failed navigation"
    int step
    string url "redacted"
    int status
  }
  CONSOLE_MESSAGE {
    int step
    string level
    string text
  }
  SCREENSHOT {
    string name PK "step_NN, after, final"
    bytes jpeg
  }
  REPORT {
    json models
    int total_findings
    json warnings
    json discarded
    int samples
  }
  FINDING {
    string id PK "F-001"
    string key "page and title slug"
    string title
    string category
    string severity
    int priority
    json agreement
    json verification
  }
  EVIDENCE {
    string persona
    int step
    string url
    string screenshot
  }
  REVIEW {
    string status "pending accepted rejected"
    string comment
    string reviewer
    json history
  }
  AGGREGATION {
    string id PK "run id"
    string input_fingerprint
    int llm_call_count
  }
  CLUSTER {
    string id PK "run id plus hash"
    string title
    int priority_score
    string recommendation
  }
  CLUSTER_REVIEW {
    string id PK "cluster id"
    string status
    json removed_findings
    json history
  }
  LLM_USAGE {
    string id PK "run id"
    json sessions "last 5"
    json screen_notes
  }
  KNOWLEDGE {
    string id PK "kn_"
    string item_type
    string status
    string severity
    string finding_key
    json revisions
    json evidence
    json absent_in
  }
```

## 5. Logical ER: digital twins

```mermaid
erDiagram
  WORKSPACE ||..o{ DIGITAL_TWIN : "data.workspace_id"
  DIGITAL_TWIN ||--|{ TWIN_VERSION : "append only"
  DIGITAL_TWIN ||--o{ OBSERVATION : "history"
  DIGITAL_TWIN ||--o{ TWIN_METRIC : "per run"
  DIGITAL_TWIN ||--o{ PROPOSAL : "decided"
  RUN |o--o{ OBSERVATION : "produced"
  RUN ||--o{ TWIN_METRIC : "measured"
  PROPOSAL |o..o| TWIN_VERSION : "approved creates"
  OBSERVATION }o..o{ PROPOSAL : "supports"

  DIGITAL_TWIN {
    string id PK
    string source "preset user"
    int current_version
    json profile
    boolean active
    string workspace_id
  }
  TWIN_VERSION {
    int version PK
    json profile
    string change_reason
    json observation_ids
  }
  OBSERVATION {
    string id PK "obs_ hash"
    int twin_version
    string observation_type
    string pattern
    string kind "measured inferred"
    string page
    string element
    float confidence
    string validation_status
    json reviews
  }
  TWIN_METRIC {
    string run_id PK
    boolean history_used
    json metrics
  }
  PROPOSAL {
    string id PK "prop_ hash"
    string trait
    string current
    string proposed
    string status
    int new_version
  }
```

Pending proposals are computed on request; only decisions are stored.

## 6. Record kinds

| Kind | Id | Scoped by | Written by |
|---|---|---|---|
| `user` | `usr_<hex>` | global | auth |
| `email` | hash of the lower-cased address | global | auth: the unique index that makes an address usable once; points at its user |
| `session` | `t_<hash>` | user | auth; deleted on logout and on a password change, purged after expiry |
| `invite_used` | the invitation's hash | itself | auth: the claim that lets an invitation be used once; purged after expiry |
| `throttle` | `<scope>:<hash>` | itself | auth: attempt counters for sign-in and sign-up; purged after expiry |
| `workspace` | `default`, `ws_<hex>` | itself | auth |
| `project` | `prj_<hex>` | `workspace_id` | projects |
| `application` | `app_<hex>` | `workspace_id` | targets |
| `journey` | `jrn_<hex>` | `workspace_id` | targets |
| `knowledge` | `kn_<hex>` | `workspace_id`, `project_id` | knowledge, pipeline |
| `aggregation` | run id | `workspace_id` | aggregate |
| `cluster_review` | cluster id | through the run | clusters |
| `integration` | `<workspace>-jira` | `workspace_id` | clusters |
| `jira_ticket` | `<run id>--<finding id>` | `workspace_id` | clusters: the ticket a finding was exported as |
| `reanalysis` | run id | `workspace_id` | routes: status of the background re-analysis |
| `llm_settings` | workspace id | `workspace_id` | llm: the workspace's primary providers |
| `llm_key` | `llmkey_<hex>` | `workspace_id` | llm |
| `llm_usage` | run id | through the run | pipeline |
| `audit` | `evt_<ms>_<hex>` | `workspace_id` | all writes |

## 7. Key JSON documents

### `runs.request`

| Field | Meaning |
|---|---|
| `journey`, `version`, `project_id`, `application_id` | What was asked |
| `personas` | Participant ids (twin ids in a twin run) |
| `twins`, `use_history`, `twin_snapshots` | Twin runs: `{id: {persona, context, history_status}}` |
| `workspace_id`, `started_by` | Ownership |
| `journey_snapshot` | Exact journey definition used |
| `target` | External runs: application, environment, base URL, preflight result |
| `briefing` | `{status, items, text, chars, candidates}` |

### Step event (`steps.data`)

| Group | Fields |
|---|---|
| Identity | `step`, `persona`, `url`, `url_after`, `at` |
| Decision | `action`, `target`, `target_name`, `target_size`, `value` (`***` for password inputs), `reason`, `expected_result`, `confidence`, `clarity`, `friction_note`, `screen_note`, `saw_image`, `llm` |
| Result | `result` (`ok`, `failed: ...`, `stale: ...`, `blocker`, `premature_finish`, `decider error: ...`), `t_start`, `t_end`, `ms` |
| Observed | `errors_visible`, `new_errors`, `empty_fields`, `no_visible_change`, `feedback_ms`, `feedback_window_ms`, `control_after`, `focus` |
| Keyboard and site | `tab_presses`, `keyboard` (`unreachable`), `mouse_only_control`, `left_site` |
| Accessibility evidence | `a11y {axe[], tab_walk {tab_stops_reached, controls_listed, no_visible_focus_indicator[], keyboard_trap, not_reachable_by_tab[]}}`, on the step where the participant first saw a page |
| Images | `screenshot`, `screenshot_after` |

The extra action `arrived` marks the goal page.

### Report (`reports.data`)

`models`, `total_findings`, `findings[]`, `discarded[]`, `warnings[]`, `notes[]`, `samples`,
`participants_analysed`, `without_screenshots[]`, `knowledge {linked, issues_updated}`, and `partial` (why the evidence is
incomplete, for instance the run time limit) when set.

A finding has `id`, `key`, `title`, `category` (friction, accessibility, technical, journey), `severity`,
`severity_rationale`, `priority`, `priority_band`, `journey`, `page`, `element`, `personas[]`, `detail`,
`explanation`, `suggested_fix`, `business_impact_note`, `evidence[]`, `model`, `agreement {seen, of}`,
`agreement_by`, and optionally `verification`, `known_issue`, `previously_rejected`.

## 8. Local file layout

```text
backend/runs/
  <run_id>/
    run.json
    findings.json
    reviews.json
    <persona_id>/
      result.json
      events.json
      step_01.jpg, step_01_after.jpg, step_NN_final.jpg
  _twins/<twin_id>/
    twin.json, versions.json, observations.json, metrics.json, proposals.json
  _records/
    <kind>.json
```

## 9. Integrity and lifecycle gaps

Closed on 2026-12-02 (see [06-improvements.md](06-improvements.md)):

| Gap | How it was closed | Issue |
|---|---|---|
| No unique index on user email or invite | `create_record` writes an `email` record and an `invite_used` claim that can exist once | SCL-02 |
| Workspace documents updated by read-modify-write | `replace_record` saves only if the stored `rev` is unchanged; `auth.update_workspace` retries | SCL-02 |
| `list_records` read a whole kind without paging | Lists are read page by page (`SUPABASE_PAGE_SIZE`); workspace, JSON and newest-N filters run in the database | SCL-01, SCL-03 |
| No delete for runs, projects, twins, users or screenshots | `DELETE` endpoints, `maintenance.purge_workspace`, `RETENTION_DAYS` | ENG-04 |
| Sessions were expired, never removed | Deleted on logout and password change; purged by the hourly sweep | SEC-04 |
| Twin ids were global across workspaces | Requested ids are combined with the workspace | BUG-12 |

Still open:

| Gap | Effect | Issue |
|---|---|---|
| Project and knowledge documents are still saved whole, without a revision check | Two people editing the same knowledge item at once can overwrite each other | SCL-02 |
| No foreign keys between records | A record can point at something that was deleted by hand | |
| Per-participant and per-step reads still return whole runs | Large runs are slow to open (replay is polled every 2 s) | SCL-03 |

If real use is planned, move `user`, `session`, `workspace`, `membership`, `project` and `knowledge` into their own
tables with foreign keys, unique indexes and a `workspace_id` index.
