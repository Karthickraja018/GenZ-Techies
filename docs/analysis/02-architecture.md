# Architecture

Describes the code at commit `abc4004`, analysed 2026-12-02. Flows are in [03-flows.md](03-flows.md), data in
[04-data-model.md](04-data-model.md).

## 1. System context

```mermaid
flowchart LR
  owner["Workspace owner<br/>settings, members, keys"]
  member["Member (UX or QA tester)<br/>runs tests, reviews"]
  viewer["Viewer<br/>read only"]
  script["Script client<br/>X-Run-Token"]

  pp(["PersonaPilot<br/>AI persona-based UX testing"])

  target["Application under test<br/>built-in demo shop or registered web app"]
  gemini["Google Gemini API"]
  groq["Groq API"]
  openai["OpenAI API"]
  anthropic["Anthropic API"]
  openrouter["OpenRouter API"]
  supa[("Supabase<br/>Postgres and Storage")]
  jira["Jira Cloud<br/>optional"]

  owner --> pp
  member --> pp
  viewer --> pp
  script --> pp
  pp -->|"drives a headless browser"| target
  pp -->|"decisions and findings"| gemini
  pp -->|"fallback models"| groq
  pp -->|"state and screenshots"| supa
  pp -->|"accepted findings"| jira
```

## 2. Containers and deployment

The intended hosting is Vercel (frontend), one Render container (backend) and Supabase (data). **Nothing is deployed
yet.** Locally the same code runs with the Vite dev server, `uvicorn`, and files under `backend/runs/`.

```mermaid
flowchart TB
  ui["Browser: React 19 single-page app<br/>built by Vite, hosted on Vercel"]

  subgraph box["Render web service: one Docker container, one Python process"]
    api["FastAPI routers<br/>app/api"]
    worker["Queue worker<br/>asyncio task, one run at a time"]
    pipe["Run pipeline<br/>app/pipeline.py"]
    agent["Agent runner<br/>Playwright, headless Chromium"]
    find["Findings, clusters, knowledge, twins"]
    llm["LLM gateway<br/>app/llm"]
    store["Store interface<br/>app/store"]
    shop["Demo shop static files<br/>/shop/v1 and /shop/v2"]
    demo["Demo order endpoint<br/>/demo-api/orders"]
  end

  db[("Supabase Postgres<br/>data and run queue")]
  bucket[("Supabase Storage<br/>private bucket: screenshots")]
  files[("Local files<br/>backend/runs, when Supabase is not set")]
  models["Gemini, Groq, OpenAI, Anthropic, OpenRouter"]
  site["Application under test"]

  ui -->|"HTTPS JSON, polled every 2 s while a run is active"| api
  api --> store
  worker -->|"claim_run"| store
  worker --> pipe
  pipe --> agent
  pipe --> find
  agent --> llm
  find --> llm
  api --> llm
  llm --> models
  agent --> shop
  agent --> demo
  agent --> site
  store --> db
  store --> bucket
  store -.-> files
```

| Deployment file | What it does |
|---|---|
| [Dockerfile](../../Dockerfile) | `python:3.12-slim`, installs requirements and Playwright's headless shell, copies `backend/` and `demo-shop/`, runs as user `app`, one `uvicorn` process on `$PORT` (10000) |
| [render.yaml](../../render.yaml) | Free Docker web service, health check `/healthz`, generates `SECRET_KEY`, `BOOTSTRAP_CODE` (the first account's setup code) and `RUN_TOKEN`, trusts the proxy header, one participant at a time, 15 s step timeout |
| [frontend/vercel.json](../../frontend/vercel.json) | Rewrites every path to `index.html` (client-side routing) and sets security headers and a content security policy |
| [.github/workflows/ci.yml](../../.github/workflows/ci.yml) | Frontend build, `ruff`, `mypy` (advisory), backend tests, browser tests |
| [frontend/vite.config.ts](../../frontend/vite.config.ts) | Dev proxy for `/api`, `/healthz`, `/screenshots`, `/shop` (not `/demo-api`) |

By default one process runs everything. The queue worker can also run apart from the API (`python -m app.worker`, with
`WORKER_ENABLED=0` on the API) or in several loops (`WORKER_CONCURRENCY`). What still lives in the memory of each
process: the model rate limiter and key cooldowns (so a second API process would count limits separately), request
metrics, and the demo order book. Sign-in and sign-up counters are in the store.

## 3. Technology stack

| Layer | Choice |
|---|---|
| Frontend | React 19.3, TypeScript 7, react-router 8.5, Vite 8.4, plain CSS, self-hosted fonts. No UI, state or chart library |
| Backend | Python 3.12, FastAPI 0.165, Pydantic 2.14, uvicorn, httpx, PyYAML, Pillow |
| Browser automation | Playwright 1.65 (Chromium) |
| AI | Gemini REST, the Anthropic Messages API and any OpenAI-compatible API (OpenAI, Groq, OpenRouter), through the project's own gateway. No vendor SDKs |
| Data | Supabase over PostgREST and Storage REST, or local JSON files |
| Security primitives | Standard library: scrypt, HMAC-SHA256, `secrets` |
| Tests | pytest (backend and one browser end-to-end test of the built frontend) |

Size: about 6,700 lines of backend application Python, 3,000 lines of tests, 7,000 lines of TypeScript.

## 4. Backend components

```mermaid
flowchart TB
  subgraph http["HTTP layer: app/api"]
    auth["auth"]
    routes["routes<br/>runs, replay, findings"]
    targets["targets<br/>applications, journeys"]
    projects["projects"]
    twins["twins"]
    know["knowledge"]
    clusters["clusters, Jira"]
    llmapi["llm keys"]
    ins["insights"]
  end

  subgraph domain["Domain"]
    pipeline["pipeline"]
    worker["worker"]
    agentpkg["agent/<br/>agent, observer, actions,<br/>deciders, context, network"]
    findings["findings/<br/>engine, digest, report, reviews"]
    aggregate["aggregate"]
    knowledge["knowledge"]
    behaviour["behaviour/<br/>registry, observations, metrics,<br/>memory, context, evolution, compare"]
    insights["insights"]
    integrations["integrations"]
  end

  subgraph infra["Infrastructure"]
    security["security"]
    egress["egress<br/>filtering proxy"]
    maint["maintenance, throttle, metrics"]
    llmkeys["llm_keys"]
    gateway["llm/<br/>gateway, limiter, ledger, providers"]
    store["store/<br/>base, local, supabase"]
    config["config"]
  end

  worker --> pipeline
  routes --> pipeline
  pipeline --> agentpkg
  pipeline --> findings
  pipeline --> knowledge
  pipeline --> aggregate
  pipeline --> behaviour
  agentpkg --> gateway
  findings --> gateway
  aggregate --> gateway
  routes --> security
  targets --> security
  clusters --> integrations
  clusters --> aggregate
  know --> knowledge
  twins --> behaviour
  ins --> insights
  llmapi --> llmkeys
  llmkeys --> gateway
  http --> store
  domain --> store
  agentpkg --> config
  pipeline --> egress
  egress --> security
  auth --> maint
```

| Module | Responsibility |
|---|---|
| [main.py](../../backend/app/main.py) | App assembly, CORS, static demo shop, worker start-up, `StoreError` to HTTP 503 |
| [api/](../../backend/app/api/) | Validation, authorization, workspace scoping, audit. Handlers read and write the store; only re-analysis, clusters, profile drafting and key checks call a model directly |
| [worker.py](../../backend/app/worker.py) | Polls every 2 s, fails stale runs, claims the oldest queued run; also runs as `python -m app.worker` |
| [pipeline.py](../../backend/app/pipeline.py) | One run end to end: participants, observations, findings, knowledge links, clusters, token ledger, heartbeat |
| [agent/](../../backend/app/agent/) | Observe, decide, validate, execute, verify, record, for one participant |
| [findings/](../../backend/app/findings/) | Evidence digest, LLM analysis, merge, screenshot check, Markdown/HTML/CSV rendering |
| [aggregate.py](../../backend/app/aggregate.py) | Groups findings by root cause |
| [knowledge.py](../../backend/app/knowledge.py) | Pre-run briefing, earlier issues, linking findings to known issues |
| [behaviour/](../../backend/app/behaviour/) | Digital twins: versions, deterministic observations and metrics, prompt context, evolution, comparison |
| [llm/](../../backend/app/llm/) | The only path to a model: routing, limits, fallback, validation, token budget |
| [store/](../../backend/app/store/) | `Store` protocol with local and Supabase implementations |
| [security.py](../../backend/app/security.py) | Passwords, tokens, signed links, secret encryption, target URL checks, site confinement |
| [egress.py](../../backend/app/egress.py) | The only way out of the participant's browser on external sites: a forward proxy that resolves hosts itself and refuses non-public addresses |
| [throttle.py](../../backend/app/throttle.py), [maintenance.py](../../backend/app/maintenance.py), [metrics.py](../../backend/app/metrics.py) | Attempt counters kept in the store; expiry, retention and deletion; request and run figures |

## 5. Frontend architecture

```mermaid
flowchart TB
  main["main.tsx<br/>BrowserRouter, SessionProvider"]
  app["App.tsx<br/>side navigation, routes"]
  session["session.tsx<br/>current user, role, workspace"]
  pages["pages/*<br/>26 routes"]
  hooks["hooks.ts<br/>useApi, useAction, useNames"]
  api["api.ts<br/>only network access: headers, cache,<br/>timeouts, errors"]
  ui["ui.tsx, chrome.tsx, feedback.tsx, icons.tsx<br/>shared components"]
  backend["FastAPI"]

  main --> app
  main --> session
  app --> pages
  pages --> hooks
  pages --> ui
  hooks --> api
  session --> api
  api --> backend
```

| Concern | How it works |
|---|---|
| Authentication | Session token and chosen workspace in `localStorage` (`pp.session`, `pp.workspace`), sent as `Authorization` and `X-Workspace` |
| Server state | `useApi` shows the last answer at once, refreshes, shares identical in-flight requests; any write clears the cache |
| Live updates | Polling every 2 s while a run is `queued`, `running` or `analyzing` |
| Roles | `canWrite` and `isOwner` hide controls; the backend enforces them |
| Failures | 90 s timeout, offline and expired-session notices, error boundary, retry buttons |
| Accessibility | Skip link, focus management, status as icon plus word, light/dark theme, phone menu, Ctrl+K jump palette |

## 6. Execution engine

| Aspect | Behaviour |
|---|---|
| Isolation | One Chromium per run, one browser context per participant |
| Concurrency | `MAX_CONCURRENT_PERSONAS` (default 1); one run per worker loop (`WORKER_CONCURRENCY`, default 1) |
| Perception | Visible controls (by tag, ARIA role, tab stop, click handler or pointer cursor, inside open shadow roots and in every frame) get a numeric `data-pp-id`; at most `MAX_ELEMENTS` (80), those on screen first; first 1,200 characters of page text; messages from `.err`, `[role=alert]`, `[aria-live=assertive]`, `error`/`invalid` classes and invalid fields |
| Actions | `click, type, scroll, select, navigate, wait, finish, report_blocker`. The model never writes selectors or code |
| Persona effects | Viewport, browser zoom (smaller layout viewport with a device scale factor, so the page reflows), keyboard-only operation with real Tab presses (80 at most, trap detection) and keys, step limit, repeat limit |
| Evidence | Screenshot before and after each action (tried twice, then skipped), timing, visible-feedback delay, control state, focus visibility, redacted network and console events; once per page, axe results and a Tab walk (`A11Y_EVIDENCE`) |
| Confinement | On external sites the participant stays on the environment's host, its subdomains and its allowed hosts; reaching another ends the session as `abandoned`. All traffic goes through the egress proxy |
| Success | URL fragment plus optional text, selector or (built-in journeys only) a JavaScript condition |
| Outcomes | `completed`, `abandoned`, `blocked` are participant results; `error` is a tool failure and is excluded from rates. A session that ended in `error` after recording steps is still analysed |
| Time limit and cancel | At `RUN_TIMEOUT_S` unfinished sessions end as `error`, the recorded steps are analysed and the report is marked `partial`. A cancel request is honoured between actions and while findings are written |

## 7. LLM gateway

Every model call is `gateway.complete(role, Schema, system, prompt, images, check)`. Lanes and role order are in
[llm.yaml](../../backend/llm.yaml).

| Lane | Model | Vision | RPM | TPM |
|---|---|---|---|---|
| `gemini_lite` | `gemini-3.5-flash-lite` | yes | 15 | 250,000 |
| `groq_qwen` | `qwen/qwen3.8-27b` (preview) | yes | 30 | 7,000 |
| `groq_gpt_oss_120b` | `openai/gpt-oss-120b` | no | 30 | 8,000 |
| `groq_gpt_oss_20b` | `openai/gpt-oss-20b` | no | 30 | 8,000 |
| `gemini_lite_31` | `gemini-3.1-flash-lite` | yes | 10 | 200,000 |
| `openai_sol` | `gpt-6.2-sol` | yes | 60 | 200,000 |
| `openai_luna` | `gpt-6-luna` | yes | 60 | 200,000 |
| `anthropic_opus` | `claude-opus-5-5` | yes | 50 | 200,000 |
| `anthropic_sonnet` | `claude-sonnet-5-5` | yes | 50 | 200,000 |
| `anthropic_haiku` | `claude-haiku-5-5` | yes | 50 | 90,000 |
| `openrouter_gemini` | `google/gemini-3.8-flash` | yes | 60 | 200,000 |
| `openrouter_qwen` | `qwen/qwen3.8-flash` | yes | 60 | 200,000 |
| `openrouter_gemma` | `google/gemma-4-31b-it:free` | yes | 20 | 100,000 |

The limits are figures recorded in the file, some of them marked there as guesses. Check them in the provider consoles.

| Role | Used by | Preference order | Task profile |
|---|---|---|---|
| `decide` | Agent | the three Gemini and Groq vision models, then OpenAI, Anthropic and OpenRouter, then the two text-only Groq models | 1 image |
| `analyse` | Findings | same as `decide` | 2 images |
| `verify` | Screenshot check | gemini_lite, groq_qwen, gemini_lite_31 | 1 image, vision required |
| `write` | Merge and cluster | gpt_oss_120b, gemini_lite, gpt_oss_20b, gemini_lite_31, groq_qwen | text |
| `persona` | Twin drafting | same as `write` | text |

(`audit` is also listed in `llm.yaml` but no code calls it.)

| Mechanism | Behaviour |
|---|---|
| Primary provider | An owner can name one provider for requests with screenshots and one for text-only requests; its models go first and the rest of the chain stays behind it |
| Keys | Workspace keys (encrypted, added in the app) before server environment keys; free keys take turns, least recently used first |
| Pacing | Per key and lane: request spacing and a 60 s token window at 80 % of the limit |
| Fitting | Drops images until the request fits; skips lanes that cannot take it |
| Validation | JSON, Pydantic schema, optional page-aware check; one repair attempt per lane |
| Failure | 429/403 rest that key on that lane; invalid key rests everywhere; other errors rest the lane; two failures per lane and key, or 120 s, raise `LLMError` |
| Budget | `RUN_TOKEN_BUDGET` (400,000): no decision images above 60 %, participants stop above 75 %, no second analysis or screenshot check above 85 %; first analysis, merge and grouping are never refused |
| Accounting | Each call is written to the run's `llm_usage` record (last 5 sessions) |
| Token savings | Stable prompt prefix, 3 recent steps in full, screen notes replacing repeat screenshots, JPEG resize to 768 or 1024 px |

To add an OpenAI-compatible provider, add lanes to `llm.yaml`. For another protocol add an adapter and register it.
To let users add its keys and choose it as primary, also extend `PROVIDERS` in [llm_keys.py](../../backend/app/llm_keys.py).

## 8. Persistence

| | `LocalStore` | `SupabaseStore` |
|---|---|---|
| Chosen when | `SUPABASE_URL` and `SUPABASE_KEY` are empty | both set (startup rejects a `postgresql://` URL or a publishable key) |
| Runs and evidence | JSON and JPEG files per run | Tables plus Storage bucket `screenshots` |
| Queue claim | asyncio lock | SQL `claim_run()` with `FOR UPDATE SKIP LOCKED` |
| Atomic twin versions | lock | SQL functions `create_twin`, `add_twin_version` |
| Retries | none | 3 attempts, except the three non-repeatable RPCs |
| Cache | none | `session`, `user`, `workspace` records for 15 s |
| Uniqueness and concurrency | lock | `create_record` (insert if absent) and `replace_record` (save if the revision is unchanged) for accounts, invitations and workspaces; other records are still read-modify-write |
| Reads | everything in memory | paged (`SUPABASE_PAGE_SIZE`); workspace, project, status, JSON containment and newest-N filters run in the database |
| Multi-process safe | no | queue, twin versions, accounts, invitations and workspaces; other records are read-modify-write |

Most business entities are JSON documents in one generic `records` table. See [04-data-model.md](04-data-model.md).

## 9. Security design

| Area | Implementation | Known gap |
|---|---|---|
| Passwords | scrypt (n=2^14, r=8, p=1), per-user salt | |
| Sessions | Random 256-bit token, only its SHA-256 stored, 7 days; deleted on logout, all others ended on a password change, expired ones purged | The token lives in the browser's `localStorage`; the content security policy limits what could read it |
| Authorization | `principal`, `writer`, `owner` dependencies; roles viewer, member, owner | |
| Tenant isolation | Every record or run is checked against the caller's workspace; foreign ids answer 404. The server's own LLM keys are used only by the workspaces in `SERVER_KEY_WORKSPACES`; sign-up closes after the first account | |
| Service credential | `X-Run-Token` equals `RUN_TOKEN`: owner of the `default` workspace | |
| Screenshots | HMAC-signed link, about 1 hour (rounded up to a quarter hour), or normal sign-in | |
| Stored secrets | Encrypt-then-MAC with an HMAC-SHA256 keystream keyed from `SECRET_KEY`; only masked hints returned | A hand-assembled construction from standard primitives; an AEAD from a library would be easier to audit (needs a new dependency) |
| Target URLs | http/https only, no embedded credentials, all DNS answers public; preflight checks each redirect; in the browser every connection goes through the egress proxy, which resolves and checks the host and connects to the checked address; service workers blocked; WebRTC UDP disabled | Network egress rules on the host would add a second layer |
| Telemetry | No headers, cookies or bodies; sensitive query values redacted; password inputs masked | Screenshots and page text go to third-party models; test data is shared with them (the participant never leaves the tested site) |
| Exports | CSV formula neutralisation; HTML escaping before PDF printing | |
| Audit | Actor, action, resource, short detail for writes, exports and deletions | Sign-in is not logged |
| Abuse limits | Failed sign-ins per e-mail and address, per address and per e-mail; sign-ups per address; runs per workspace and per day; all counted in the store | Model rate limits are per process |
| Response headers | `nosniff`, `X-Frame-Options`, `Referrer-Policy`, a locked-down content security policy, HSTS over https; `/docs` off by default | |
| Roles on screen vs server | Server enforces | |

Issue ids refer to [06-improvements.md](06-improvements.md).

## 10. Configuration

| Variable | Default | Purpose |
|---|---|---|
| `GEMINI_API_KEY`, `GROQ_API_KEY`, `OPENAI_API_KEY`, `ANTHROPIC_API_KEY`, `OPENROUTER_API_KEY` | none | Server LLM keys (or add keys in the app). Each may hold several keys separated by commas, which take turns; `<NAME>_API_KEYS` also works |
| `SUPABASE_URL`, `SUPABASE_KEY` | none | Both or neither; the key must be the secret or service-role key |
| `SECRET_KEY` | random per process | Signs links, encrypts API keys and Jira tokens. Needed for stable links and for saving secrets |
| `ALLOW_SIGNUP` | unset | Unset: open until the first account exists. `1`: always open. `0`: invitation codes only |
| `BOOTSTRAP_CODE` | none | If set, the first account must enter it |
| `SERVER_KEY_WORKSPACES` | `default` | Workspaces that may use the server's own LLM keys (`*` for all) |
| `TRUST_PROXY` | off | `1` behind a trusted proxy: the client address is the last `X-Forwarded-For` entry |
| `MAX_RUNS_PER_DAY`, `MAX_ACTIVE_RUNS_TOTAL` | 40, 10 | Per workspace in 24 hours; waiting or running on the server |
| `RETENTION_DAYS` | 0 | Delete finished runs older than this; 0 keeps everything |
| `WORKER_CONCURRENCY` | 1 | Worker loops in this process |
| `ANALYSE_CONCURRENCY`, `MAX_ELEMENTS`, `A11Y_EVIDENCE` | 2, 80, 1 | Model calls at once while writing findings; controls listed per page; accessibility evidence |
| `SUPABASE_PAGE_SIZE` | 1000 | Rows per request; set it to the project's "Max rows" if lower |
| `EXPOSE_API_DOCS`, `APP_URL` | off, none | Serve `/docs`; frontend address for report links |
| `ALLOW_PRIVATE_TARGETS` | off | Local development only |
| `RUN_TOKEN` | none | Service credential |
| `CORS_ORIGINS` | the two localhost:5173 origins | Allowed frontend origins |
| `CORS_ORIGIN_REGEX` | none | Allowed origins as a regular expression |
| `PORT` | 8000 (Docker 10000) | Also used to build the demo shop URL |
| `SHOP_BASE_URL` | local `/shop` | Demo shop address; needed by a worker that runs apart from the API |
| `RUNS_DIR` | `backend/runs` | Local store folder |
| `WORKER_ENABLED` | `1` | `0`: this process does not claim runs |
| `MAX_CONCURRENT_PERSONAS` | 1 | Participants in parallel |
| `STEP_TIMEOUT_MS` | 8000 | Per browser action |
| `PERSONA_TIMEOUT_S` | 600 | Per participant, including model waits |
| `RUN_TIMEOUT_S` | 1800 | All participants of a run |
| `FEEDBACK_WINDOW_MS` | 1200 | Watch time for visible change after a click |
| `RUN_TOKEN_BUDGET` | 400000 (minimum 10000) | Tokens per run |
| `ANALYSE_SAMPLES` | 2 (1 to 3) | Analyses per session |
| `VERIFY_FINDINGS` | `1` | Screenshot check |
| `LLM_MODEL_<LANE>` | from `llm.yaml` | Override a lane's model |
| `VITE_API_URL` (frontend) | empty | Backend URL for deployed builds |
| `API_PROXY` (frontend dev) | `http://127.0.0.1:8000` | Vite proxy target |

## 11. Fixed limits

| Limit | Value |
|---|---|
| Active runs (queued, running, analyzing) | 3 per workspace, 10 on the server |
| Runs started per workspace in 24 hours | 40 |
| Participants per run | 1 to 8 |
| Steps per participant | the lower of persona and journey limits, at most 60 |
| Worker poll, heartbeat, stale-run timeout | 2 s, 30 s, 300 s |
| Stop after consecutive bad decisions, false "finish" claims | 3, 2 |
| Stored network events and console messages per participant | 400, 80 |
| Briefing | 10 items, 1,800 characters |
| Findings per analysis, keyframes, evidence per finding, participants checked | 12, 2, 6, 3 |
| History patterns stored per twin context, shown per decision | 8, 5 |
| Dashboard findings, analytics runs, "All findings" runs | 25, 50, 25 newest |
| Failed sign-ins | 5 in 5 minutes per e-mail and address; 30 per address; 60 an hour per e-mail. Sign-ups: 10 an hour per address |
| API keys per provider and workspace | 10 |
| Environments per application | 1 to 6 |
| Frontend request timeout | 90 s |

## 12. Design decisions that shape the code

From [decision.md](../../decision.md) (113 entries):

| Decision | Consequence |
|---|---|
| 8, 10: one gateway, vendor-neutral JSON validated with Pydantic | Providers are configuration |
| 15: in-process worker with a database queue | Cheap hosting; can be split out later |
| 16: `Store` interface | Offline development and tests |
| 21: `error` outcome for tool failures | LLM outages never become UX findings |
| 30, 52, 59: snapshot twins, journey, target and briefing into the run | Runs are reproducible and auditable |
| 34: evolution needs two runs of accepted evidence and a human approval | No silent drift |
| 83 to 85: findings come from the LLM only | No rule detectors or template findings; no model means a failed run |
| 86 to 94: request fitting, token budget, second opinion, screenshot check | Works within free-tier limits |
