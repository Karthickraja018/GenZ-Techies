# Project context and working instructions

Read this first (people and AI assistants), then [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) and
[decision.md](decision.md).

## What we are building

**AI Persona-Based UX Testing Agent** (code name PersonaPilot). Virtual personas with different
abilities, goals and behaviours run user journeys on a demo web app using browser automation and an
LLM. Each step is recorded; usability and accessibility problems are found, explained and
prioritized; a UX/QA reviewer accepts or rejects them.

Direction since 2026-11-28: a **Behavioural Digital Twin testing platform**. Persistent twins accumulate
human-validated behaviour history that informs later sessions. Twins are simulations, not models of real
people. Design: [docs/BEHAVIOURAL_INTELLIGENCE.md](docs/BEHAVIOURAL_INTELLIGENCE.md).

Hackathon project, 3 people.

### Mandatory for the demo
- R1: at least 3 personas complete one journey on the demo app.
- R2: step-by-step replay with screenshots.
- R3: usability and accessibility findings with explanations (contrast, labels, keyboard navigation,
  dead ends, confusing labels, excessive steps, unclear errors).
- R4: prioritized report with severity and suggested fixes.

### Also expected
Persona library (goals, abilities, behaviours), demo app with planted issues, human review step.

### Bonus
Before/after comparison of two app versions, abandonment heatmap, Jira export.

## Constraints
- Stack: React (Vercel), FastAPI (Render free plan), Playwright, Supabase.
- LLM: free Gemini and Groq keys, image-capable models, real LLM in the live demo.
- Test the backend and the frontend before pushing.
- Smallest change that meets the requirement; no rewrites without a reason.

## Run it

From `backend/`, in PowerShell:

```powershell
python -m venv .venv; .\.venv\Scripts\Activate.ps1
python -m pip install -r requirements-dev.txt
playwright install chromium
copy .env.example .env          # add keys; leave Supabase empty for local files
uvicorn app.main:app --port 8000     # no --reload on Windows; set PORT if you change the port
python -m pytest -q tests
python run_agent.py --journey buy
python run_agent.py --journey buy --twins first_time,low_vision,impatient
python run_agent.py --journey buy --twins first_time --no-history
```

LLM keys: put them in `.env`, or set `SECRET_KEY` there and add several per provider on the **AI providers** page.
When one key reaches its limit the next one takes over; the page also lists the supported vision models. Add a
model in `backend/llm.yaml`.

Sign in: open the frontend and create an account. The first account becomes owner of the `default` workspace,
which holds everything created before accounts existed. Invite colleagues under Settings.

Start a run through the API (scripts can use the optional `RUN_TOKEN` as `X-Run-Token`):

```powershell
Invoke-RestMethod -Method Post http://localhost:8000/api/runs -ContentType application/json -Body '{"journey":"buy"}'
```

Frontend, from `frontend/` (Node 20.19 or newer): `npm install`, then `npm run dev` for
http://localhost:5173 (it proxies to port 8000; set `API_PROXY` in `.env.local` for another address).
`npm run build` type-checks and builds; the browser test in `backend/tests` needs that build.

## Record the demo video

With the API and the frontend running, from `backend/` in PowerShell:

```powershell
$env:DEMO_EMAIL = "demo.owner@example.com"; $env:DEMO_PASSWORD = "<owner password>"
python record_demo.py                      # live LLM run (v1, 3 twins), then a tour of the results
python record_demo.py --run <run id>       # fallback: tour an existing run, no LLM quota
```

The browser is recorded without sound, with captions on screen; the `.webm` file is written to `demo-recordings/`
(not committed). Add `--headed` to watch it while it records. The tour accepts one pending finding.

## Set up Supabase
1. Create a project; open the SQL editor; run `backend/supabase/schema.sql`, then
   `backend/supabase/migrations/002_behavioural_intelligence.sql`, `003_records.sql`, `004_accounts_and_cancel.sql` and `005_cancel_requested.sql`.
2. `SUPABASE_URL` is the project URL, `https://<project-ref>.supabase.co`, **not** the
   `postgresql://` connection string.
3. `SUPABASE_KEY` is the **secret** key (`sb_secret_...`) or legacy `service_role` key, **not** the
   publishable key. Never put it in the frontend or in git.

## Deploy to Render
1. Push the repository to GitHub.
2. Render dashboard -> New -> Blueprint -> select the repo (`render.yaml`).
3. Enter `GEMINI_API_KEY`, `GROQ_API_KEY`, `SUPABASE_URL`, `SUPABASE_KEY`, `CORS_ORIGINS`.
4. Copy the generated `RUN_TOKEN`; it is needed to start runs and review findings.
5. Check `/healthz` and `/api/status`, then start a run.

## Deploy the frontend to Vercel
1. Import the repository and set the root directory to `frontend` (framework: Vite).
2. Set `VITE_API_URL` to the Render URL. No other variable belongs in the frontend.
3. Add the Vercel URL to `CORS_ORIGINS` on Render.
4. Sign up, then set `ALLOW_SIGNUP=0` on Render so further accounts need an invitation code.

## Current state and next tasks

See [STATUS.md](STATUS.md).

## Working rules
- Record every decision in `decision.md`; keep `STATUS.md` current.
- UI changes follow the project skills in `.claude/skills/`: `frontend-design` (visual direction) and
  `web-design-guidelines` (interaction, accessibility and copy rules; run `/web-design-guidelines frontend/src` to
  review). They are part of the repo, so nothing needs installing. Design tokens are at the top of
  `frontend/src/styles.css`. Keep the button labels the browser test relies on.
- Findings come from the LLM only (`app/findings/engine.py`); add no rule-based detectors or template findings.
- All LLM calls go through `app/llm`. All persistence goes through the `Store` interface.
- Only accepted observations may reach a prompt or change a twin. Versions are never edited.
- Never commit `.env` or keys. Never set `ALLOW_PRIVATE_TARGETS=1` on a public server.
- Run the tests before pushing.
- Send only demo data to free LLM tiers.
