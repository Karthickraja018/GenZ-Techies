# Architecture

Status words used below: **built** (in the repo and tested locally), **planned** (not written yet).
Current progress and verification are tracked in [STATUS.md](../STATUS.md).

## 1. System

```
Vercel: React frontend (built, not deployed)
   | REST, polling every 2 s
Render free web service: one FastAPI process
   |- API (app/api)               built
   |- Queue worker (app/worker)   built, one run at a time
   |    |- Agent runner (Playwright: 1 browser, 1 context per persona)
   |    |- Findings pipeline (detect -> merge -> score -> write)
   |    '- LLM gateway: router -> rate limiter -> provider adapter
   |                                              |- Gemini
   |                                              '- OpenAI-compatible (Groq, others)
   '- Demo shop (static, /shop/v1)
Supabase: Postgres (data and queue) + Storage (screenshots)   built
```

Without `SUPABASE_URL` and `SUPABASE_KEY` the same code stores everything in `backend/runs/`.

## 2. Code layout

```
backend/
  app/
    main.py            app setup, CORS, shop, worker startup
    api/               routes, twins, projects, insights (dashboard and analytics)
    insights.py        read-only summaries for dashboard, analytics and heatmap
    worker.py          claims queued runs
    pipeline.py        one run: personas -> findings -> report
    llm/               base, gateway, limiter, providers/
    agent/             agent (loop), deciders, actions, observer, a11y
    findings/          engine (rules, merge, score, writer), report (markdown)
    behaviour/         digital twins, observations, metrics, context, evolution, comparison
    runs.py            twin snapshots for a run
    store/             base (contract), local, supabase
    personas.json  journeys.json  config.py
  llm.yaml             lanes, limits, role chains
  supabase/            schema.sql and migrations/
  tests/
  run_agent.py         command-line runner
demo-shop/             v1 flawed target, v2 corrected, planted_issues.json
frontend/              React + TypeScript + Vite: src/pages, api.ts (only backend access)
```

## 3. LLM gateway

All model calls go through `Gateway.complete(role, Schema, system, prompt, images=..., check=...)`.

| Step | Behaviour | State |
|---|---|---|
| Choose a lane | First lane in the role's chain that has a key and is free within `max_wait` | built |
| Pace | Per-lane request spacing and a 60 s token window, at 80% of the limit | built |
| Call | Provider adapter; images dropped for non-vision lanes | built |
| Validate | JSON parsed into a Pydantic model, plus an optional page check | built |
| Repair | One retry on the same lane with the rejection reason | built |
| Fall back | 429 rests the lane for `retry-after`; daily quota 1 h; 401/403/404 10 min; 5xx 15 s | built |
| Give up | Two failures per lane or `deadline` reached raises `LLMError` | built |
| Daily counters and pre-flight budget check | Refuse a run that cannot finish | planned |
| Decision cache | Free repeat runs in development; off for the live demo | planned |
| Circuit breaker, call logging table | | planned |

Add a provider: for an OpenAI-compatible API add a lane in `llm.yaml`; otherwise add one module in
`app/llm/providers/` and register it in `ADAPTERS`.

### Models and limits (collected 2026-11-27, verify in your own consoles)

| Lane | Model | Limits used | Source quality |
|---|---|---|---|
| `gemini_lite` (primary) | `gemini-3.5-flash-lite` | 15 RPM, 250K TPM, 500 RPD | limits are third-party figures |
| `groq_qwen` (fallback) | `qwen/qwen3.8-27b` (preview) | 30 RPM, 8K TPM, 1K RPD, 200K TPD | Groq docs; tab (free or developer) unclear |

Groq counts 2,048 tokens per image, so it manages about 2 image calls a minute.
Gemini quotas apply per project and Groq quotas per organization, so extra keys add nothing.

### Reducing calls

| Technique | State |
|---|---|
| Screenshot sent only on a new page, a visible error, or a click with no effect | built |
| Findings text written in batches of 15 | built |
| Action batching: up to 5 actions per call, stop on URL change or error (about 16 calls per persona down to about 8) | planned |
| One shared visual audit call per unique page | planned |

Today a 3-persona `buy` run needs about 46 decision calls, so at least 4 minutes at 12 RPM.
This is arithmetic, not a measurement.

## 4. Agent loop

observe -> screenshot -> decide -> validate -> execute -> verify -> record.

- `screenshot` is what the persona saw; `screenshot_after` is what the action produced.
- The goal page is recorded as an `arrived` event.
- Success needs the URL **and** a page condition (`journeys.json` -> `success`).
- `finish` is rejected unless the success condition holds.
- Outcomes: `completed`, `abandoned`, `blocked` are persona results. `error` is our failure and
  never produces a journey or friction finding.
- Stops: step limit, persona timeout, same action repeated, 3 decision failures in a row.

## 5. Personas

Built: three presets in `app/personas.json` (first-time, low-vision, impatient).

Planned:

```
Persona: id, name, source (preset|generated), version, description, goals[],
         behaviors {reading, exploration, tech_literacy, error_recovery},
         browser {viewport, zoom, keyboard_only},
         limits {max_steps, max_same_action, patience 0-100}
```

- More presets: keyboard-only motor-impaired, older low-literacy, mobile shopper, non-native speaker.
- `POST /api/personas/generate {description}` -> LLM -> schema validation and clamping -> draft ->
  user edits and saves.
- The model may only set browser behaviours the runner implements.
- Patience drops on failed actions, errors, no feedback, repeated questions and low clarity.

Digital twins extend these presets with persistent identity, immutable versions and validated behaviour
history: see **[Behavioural Intelligence Engine](BEHAVIOURAL_INTELLIGENCE.md)** (built, backend only).

## 6. Data

| Table | Content |
|---|---|
| `runs` | status, request, summary, error, heartbeat |
| `persona_runs` | persona snapshot, outcome, accessibility results |
| `steps` | one row per event, written live |
| `reports` | findings report per run |
| `reviews` | latest decision per finding plus its history |
| `records` | JSON documents by kind: users, workspaces, sessions, projects, applications, journeys, knowledge, aggregations, cluster reviews, integrations, audit (migrations 003, 004) |
| Storage bucket `screenshots` | private; served through the API |

Queue: `claim_run()` uses `FOR UPDATE SKIP LOCKED`. A run whose heartbeat is older than 5 minutes is
marked failed. Twin tables come from `supabase/migrations/002_behavioural_intelligence.sql`.
Planned tables: `llm_calls`, `decision_cache`.

## 7. API

| Method and path | Purpose |
|---|---|
| `GET /healthz`, `GET /api/status` | liveness; store, LLM lanes, token requirement |
| `GET /api/personas`, `GET /api/journeys` | reference data |
| `POST /api/runs` (token) | queue a run: `{journey, personas, decider: "llm"|"mock", version}` |
| `GET /api/runs`, `GET /api/runs/{id}` | list; status with live per-persona progress |
| `GET /api/runs/{id}/replay?persona=` | timeline with screenshot URLs |
| `GET /api/runs/{id}/findings` | prioritized findings with review status |
| `PATCH /api/runs/{id}/findings/{fid}/review` (token) | accept, reject or reset |
| `GET /api/runs/{id}/report` | markdown report including reviews |
| `GET /api/runs/{id}/metrics` | completion and acceptance rates |
| `GET /api/runs/{id}/findings.csv` | findings with review state |
| `GET, POST /api/projects`, `GET, PATCH /api/projects/{id}` (writes need token) | projects; `POST /api/runs` takes `project_id`, `GET /api/runs?project_id=` filters |
| `GET /api/dashboard?project_id=` | counts, review queue, activity |
| `GET /api/analytics?project_id=&journey=&version=&decider=&persona=` | outcomes, finding distribution, abandonment heatmap |

Since 2026-11-28 every data endpoint needs `Authorization: Bearer <session>` (or the optional `X-Run-Token` service
credential) and is scoped to one workspace (`X-Workspace`). Further groups: `/api/auth/*`, `/api/workspaces/*`,
`/api/audit`, `/api/applications/*`, `/api/journeys/*`, `/api/knowledge/*` and `/api/projects/{id}/knowledge|known-issues|search|summary|recurring-issues`,
`/api/runs/{id}/cancel|briefing|network-events|interaction-events|interactions/{group}|issue-clusters|aggregate|jira|report.pdf`,
`/api/issue-clusters/*`, `/api/integrations/jira`, `/api/findings`, `/demo-api/orders`. Full list: `/docs` (65 paths).
Twin, validation, evolution and comparison endpoints are listed in
[BEHAVIOURAL_INTELLIGENCE.md](BEHAVIOURAL_INTELLIGENCE.md#9-api). Interactive docs: `/docs`.

## 8. Hosting on Render's free plan

| Constraint | Handling |
|---|---|
| 512 MB RAM | One persona at a time (`MAX_CONCURRENT_PERSONAS=1`), headless shell only. Measured peak on Windows for a mock run: about 316 MB private, 475 MB resident. Linux not measured |
| 0.1 CPU | Step timeout raised to 15 s. Run time on Render not measured |
| Spins down after 15 idle minutes | Keep the UI polling during runs; open the site a few minutes before the demo |
| Ephemeral filesystem | Supabase is required for data to survive |
| No background workers | Worker runs inside the web process |

Fallback if Render cannot run the browser: run the same app on a laptop with the same Supabase
variables. Set `WORKER_ENABLED=0` on Render so only the laptop claims runs.

## 9. Scaling later

1. Run the worker as its own service (the queue already supports several workers).
2. Move rate limiter state to a shared store such as Redis before adding a second worker.
3. Raise persona concurrency with more memory.
