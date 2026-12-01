# GenZ-Techies: PersonaPilot

AI persona-based UX testing: virtual personas and reusable digital twins run journeys on a demo shop, every
step is recorded, and an LLM writes prioritized findings from that evidence for human review.

## Run it locally

Backend (PowerShell, from `backend/`):

```powershell
python -m pip install -r requirements-dev.txt
playwright install chromium
copy .env.example .env      # add LLM keys; leave Supabase empty to use local files
uvicorn app.main:app --port 8000
```

Frontend (second terminal, from `frontend/`; Node 20.19 or newer):

```powershell
npm install
npm run dev                 # http://localhost:5173
```

A run needs an LLM API key (Gemini or Groq): put it in `.env` or add it on the **AI providers** page. There is no
scripted or rule-based mode. If the server has `RUN_TOKEN` set, enter it under **Settings**.

## How findings are made

For each participant a vision model receives a compact digest of the recorded steps, requests and console messages
and up to two resized screenshots, and reports the problems that evidence shows, with severity, priority,
explanation and fix. When the run's token budget allows, each session is analysed a second time, preferably by
another model, and each finding shows in how many analyses it appeared. One call merges the same problem across
participants and analyses; a vision model then checks each finding against the screenshot it cites, and findings it
rejects stay listed as discarded. Code only checks that each finding cites steps that exist. If the model cannot be
reached, the run fails instead of showing substitute findings. The run page shows the tokens spent per task.

`python eval/eval_findings.py --live` (from `backend/`) scores findings against the planted problems of the demo shop.

## Demo walk-through

1. **Projects**: create a project, then **Start test run**: journey *Buy a product*, demo shop v1, three twins.
2. Watch progress, open **Replay**, then **Review findings**: accept or reject.
3. **Digital twins**: accept observations. Later runs receive them as history.
4. Start the same run on demo shop **v2**, then **Compare** the two runs.
5. **Analytics and heatmap** shows where participants stopped. Export the report from the run page.

## Test

```powershell
cd frontend; npm run build      # also type-checks
cd ../backend; python -m pytest -q tests
```

Tests need no API key: `backend/tests/fakes.py` stands in for the model. The browser test of the frontend is skipped
until the frontend is built.

## Documents

- [STATUS.md](STATUS.md): what is verified and what is next
- [docs/IMPLEMENTATION_PLAN.md](docs/IMPLEMENTATION_PLAN.md): phases
- [docs/FEATURE_IMPLEMENTATION_MATRIX.md](docs/FEATURE_IMPLEMENTATION_MATRIX.md): status of every feature
- [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md), [docs/BEHAVIOURAL_INTELLIGENCE.md](docs/BEHAVIOURAL_INTELLIGENCE.md): design
- [instruction.md](instruction.md): context and deployment
- [decision.md](decision.md): decision log
