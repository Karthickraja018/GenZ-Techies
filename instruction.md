# Project context and working instructions

Read this first (people and AI assistants), then [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) and
[decision.md](decision.md).

## What we are building

**AI Persona-Based UX Testing Agent** (code name PersonaPilot). Virtual personas with different
abilities, goals and behaviours run user journeys on a demo web app using browser automation and an
LLM. Each step is recorded; usability and accessibility problems are found, explained and
prioritized; a UX/QA reviewer accepts or rejects them.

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
- Backend first, tested; frontend after.
- Smallest change that meets the requirement; no rewrites without a reason.

## Run it

From `backend/`, in PowerShell:

```powershell
python -m venv .venv; .\.venv\Scripts\Activate.ps1
pip install -r requirements-dev.txt
playwright install chromium
copy .env.example .env          # add keys; leave Supabase empty for local files
uvicorn app.main:app --port 8000     # no --reload on Windows; set PORT if you change the port
python -m pytest -q tests
python run_agent.py --journey buy --decider mock
python run_agent.py --journey buy --decider llm
```

Start a run through the API:

```powershell
Invoke-RestMethod -Method Post http://localhost:8000/api/runs -ContentType application/json -Body '{"decider":"mock","journey":"buy"}'
```

## Set up Supabase
1. Create a project; open the SQL editor; run `backend/supabase/schema.sql`.
2. `SUPABASE_URL` is the project URL, `https://<project-ref>.supabase.co`, **not** the
   `postgresql://` connection string.
3. `SUPABASE_KEY` is the **secret** key (`sb_secret_...`) or legacy `service_role` key, **not** the
   publishable key. Never put it in the frontend or in git.

## Deploy to Render
1. Push the repository to GitHub.
2. Render dashboard -> New -> Blueprint -> select the repo (`render.yaml`).
3. Enter `GEMINI_API_KEY`, `GROQ_API_KEY`, `SUPABASE_URL`, `SUPABASE_KEY`, `CORS_ORIGINS`.
4. Copy the generated `RUN_TOKEN`; it is needed to start runs and review findings.
5. Check `/healthz` and `/api/status`, then run a mock run, then an LLM run.

## Current state (update when it changes)

Date: 2026-11-28.

| Area | State |
|---|---|
| LLM gateway, Gemini and Groq adapters, pacing, fallback | Built. Real `register` run (1 persona) passed on Gemini and on Groq alone. Longer runs and rate-limit behaviour not tried live |
| Async runner, screenshot and success-check fixes, crash handling | Built, tested with the mock decider |
| API, queue worker, local store | Built, tested |
| Supabase store and schema | Built; request shapes tested. **Not run against a real project** |
| Dockerfile, render.yaml | Written. **Image never built, not deployed** |
| Frontend | Not started |
| Persona generator, action batching, visual audit, patience model, decision cache | Not started |
| Missing-label detector, merging repeated contrast findings, real Tab-key navigation | Not started |
| `demo-shop/v2`, heatmap, Jira export | Not started |

## Next tasks, in order
1. Run a full 3-persona `buy` journey with the real LLM; check the limits in `backend/llm.yaml`.
2. Run `schema.sql` in the Supabase project, set the secret key, and verify a run end to end.
3. Deploy to Render; measure run time and watch memory.
4. Action batching, patience model, visual audit, label detector, finding merge.
5. Freeze the API, then build the frontend.

## Working rules
- Record every decision in `decision.md`; keep this file's state and next tasks current.
- All LLM calls go through `app/llm`. All persistence goes through the `Store` interface.
- Never commit `.env` or keys.
- Run the tests before pushing.
- Send only demo data to free LLM tiers.
