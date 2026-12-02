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
   |                                              |- Gemini, Anthropic (own adapters)
   |                                              '- OpenAI-compatible (OpenAI, Groq, OpenRouter)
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
    llm/               base, gateway (routing, fitting), limiter, ledger (token budget), images, providers/
    agent/             agent (loop), deciders, context (decision prompts), actions, observer, network
    findings/          engine (analyse, second opinion, merge, verify), digest (evidence), report
    behaviour/         digital twins, observations, metrics, context, evolution, comparison
    runs.py            twin snapshots for a run
    store/             base (contract), local, supabase
    personas.json  journeys.json  config.py
  llm.yaml             lanes, limits, role chains
  supabase/            schema.sql and migrations/
  tests/
  run_agent.py         command-line runner
  eval/eval_findings.py  scores findings against demo-shop/planted_issues.json
demo-shop/             v1 flawed target, v2 corrected, planted_issues.json
frontend/              React + TypeScript + Vite: src/pages, api.ts (only backend access)
```

## 3. LLM gateway

All model calls go through `Gateway.complete(role, Schema, system, prompt, images=..., check=...)`.

| Step | Behaviour | State |
|---|---|---|
| Fit | Per lane, drop screenshots (least important last) until the estimate fits its per-minute budget and `max_images` (task profile in `llm.yaml` `tasks`); skip a lane it cannot fit, and lanes without vision when the task requires it | built |
| Order | The workspace's primary provider for this kind of request (with screenshots, or text only) moves to the front; for screenshots only its models that can see them | built |
| Choose a lane | First lane in the role's chain with a key that is free within `max_wait`; `avoid` moves lanes to the end (second opinions) | built |
| Choose a key | The lane's key that is free soonest; among equals the workspace's keys come before the server's, and the one used longest ago first, so keys take turns | built |
| Pace | Per key and lane: request spacing and a 60 s token window, at 80% of the limit | built |
| Call | Provider adapter; images dropped for non-vision lanes | built |
| Validate | JSON parsed into a Pydantic model, plus an optional page check | built |
| Repair | One retry on the same lane with the rejection reason | built |
| Rotate | 429 rests that key on that lane for `retry-after` (daily quota 1 h), 403 for 10 min; a key out of credit (402 and the providers' billing errors) for 10 min; an invalid key rests on all of the provider's lanes for 10 min | built |
| Fall back | Failures any key would hit rest the lane for all keys: 404 10 min, 5xx 15 s | built |
| Give up | Two failures per lane and key, or `deadline` reached, raises `LLMError` | built |
| Estimate | Characters / 4, scaled per lane by a moving average of the prompt tokens providers report | built |
| Record | Every call and failure goes to the run's token ledger (`llm_usage` record, `GET /api/runs/{id}/llm-usage`) with cached tokens where the provider reports them | built |
| Daily counters | | planned |

Add a provider: for an OpenAI-compatible API add lanes in `llm.yaml` (the provider is the lane's `key_env` without
`_API_KEY`); otherwise add one module in `app/llm/providers/` and register it in `ADAPTERS`. To let users add its keys
and choose it as primary in the app, also add it to `PROVIDERS` in `app/llm_keys.py`. Adapters: `gemini`, `anthropic`
(Messages API, version `2026-10-21`, no `temperature`), `openai_compat` (OpenAI, Groq), `openrouter` (`max_tokens`,
key checked with `/key`).

Keys: `app/llm_keys.py` reads the workspace's keys (encrypted records of kind `llm_key`) and its primary providers
(record kind `llm_settings`) and returns a view of the shared gateway (`gateway.with_keys`), so usage and cooldowns are
shared. A server variable may hold several keys separated by commas. Usage and cooldowns are kept in
memory and reset on restart.

### Models and limits (collected 2026-11-27, verify in your own consoles)

| Lane | Model | Limits used | Source quality |
|---|---|---|---|
| `gemini_lite` (primary) | `gemini-3.5-flash-lite` | 15 RPM, 250K TPM, 500 RPD | limits are third-party figures |
| `groq_qwen` (fallback) | `qwen/qwen3.8-27b` (preview) | 30 RPM, 8K TPM, 1K RPD, 200K TPD | Groq docs; tab (free or developer) unclear |
| `openai_sol`, `openai_luna` | `gpt-6.2-sol`, `gpt-6-luna` | 60 RPM, 200K TPM (guess) | model ids from OpenAI's docs 2026-12-02; billed per token |
| `anthropic_opus`, `_sonnet`, `_haiku` | `claude-opus-5-5`, `claude-sonnet-5-5`, `claude-haiku-5-5` | 50 RPM, 90K to 200K TPM (cautious guess; Anthropic's Start tier is higher) | model ids from Anthropic's docs; billed per token |
| `openrouter_gemini`, `_qwen`, `_gemma` | `google/gemini-3.8-flash`, `qwen/qwen3.8-flash`, `google/gemma-4-31b-it:free` | 60 RPM (free model 20), 200K TPM (guess) | OpenRouter's public model list 2026-12-02 |

Screenshots are resized before sending (768 px for decisions, 1024 px for findings; `app/llm/images.py`). Groq's
vision model allowed 7,000 input tokens a minute on 2026-12-01, so it takes one resized screenshot per request.
Gemini quotas apply per project and Groq quotas per organization, so an extra key adds capacity only if it comes
from a different one. Check that the provider's terms allow the accounts you use.

### AI tasks and context engineering

| Task (role) | Models tried first | Context | Output |
|---|---|---|---|
| `decide` | vision | stable prefix (persona, profile, briefing, goal, test data) then: accepted history for this page, a one-line summary of older steps, the last 3 steps, the page, a screen note or one screenshot | one action, plus a neutral note on the screen when it saw one |
| `analyse` | vision | session digest (repeats collapsed, requests grouped, console deduplicated) and up to 2 keyframes | findings citing steps |
| `analyse`, second sample | another model | the same | findings; agreement is measured after merging |
| `write` (merge, group) | text | finding summaries | groups |
| `verify` | vision only | one finding and the screenshot it cites | keep, revise or drop (dropped ones stay listed) |
| `persona` | text | a description | a twin profile |

| Technique | State |
|---|---|
| Screenshot sent only on a new page, a visible error, or a click with no effect | built |
| Screen notes: a screen seen once with the same zoom and window gets the model's earlier description instead of the image, for every participant of the run | built |
| Stable prompt prefix first and compact JSON, so provider prompt caches can reuse it | built |
| Token budget per run (`RUN_TOKEN_BUDGET`): no screenshots for decisions above 60 %, participants stop above 75 %, second opinions and checks only below 85 %; the first analysis is never refused | built |
| Re-analysis from stored evidence (`POST /api/runs/{id}/reanalyse`), no browser | built |
| Action batching: several actions per call | planned |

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
history: see **[Behavioural Intelligence Engine](BEHAVIOURAL_INTELLIGENCE.md)** (built, with its own screens).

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
| `POST /api/runs` (token) | queue a run: `{journey, personas, version}` |
| `GET /api/runs`, `GET /api/runs/{id}` | list; status with live per-persona progress |
| `GET /api/runs/{id}/replay?persona=` | timeline with screenshot URLs |
| `GET /api/runs/{id}/findings` | prioritized findings with review status |
| `PATCH /api/runs/{id}/findings/{fid}/review` (token) | accept, reject or reset |
| `GET /api/runs/{id}/report` | markdown report including reviews |
| `GET /api/runs/{id}/metrics` | completion and acceptance rates |
| `GET /api/runs/{id}/findings.csv` | findings with review state |
| `GET, POST /api/projects`, `GET, PATCH /api/projects/{id}` (writes need token) | projects; `POST /api/runs` takes `project_id`, `GET /api/runs?project_id=` filters |
| `GET /api/dashboard?project_id=` | counts, review queue, activity |
| `GET /api/analytics?project_id=&journey=&version=&persona=` | outcomes, finding distribution, abandonment heatmap |

Since 2026-11-28 every data endpoint needs `Authorization: Bearer <session>` (or the optional `X-Run-Token` service
credential) and is scoped to one workspace (`X-Workspace`). Further groups: `/api/auth/*`, `/api/workspaces/*`,
`/api/audit`, `/api/applications/*`, `/api/journeys/*`, `/api/knowledge/*` and `/api/projects/{id}/knowledge|known-issues|search|summary|recurring-issues`,
`/api/runs/{id}/cancel|briefing|network-events|interaction-events|interactions/{group}|issue-clusters|aggregate|jira|report.pdf`,
`/api/issue-clusters/*`, `/api/integrations/jira`, `/api/findings`, `/demo-api/orders`. Full list: [analysis/05-api-reference.md](analysis/05-api-reference.md) (`/docs` is off unless `EXPOSE_API_DOCS=1`).
Twin, validation, evolution and comparison endpoints are listed in
[BEHAVIOURAL_INTELLIGENCE.md](BEHAVIOURAL_INTELLIGENCE.md#9-api). Interactive docs: `/docs`.

## 8. Hosting on Render's free plan

| Constraint | Handling |
|---|---|
| 512 MB RAM | One persona at a time (`MAX_CONCURRENT_PERSONAS=1`), headless shell only. Measured peak on Windows for a run with the former scripted decider: about 316 MB private, 475 MB resident. Linux not measured |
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
