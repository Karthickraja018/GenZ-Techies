# GenZ-Techies: PersonaPilot

AI persona-based UX testing: virtual personas and reusable digital twins run journeys on a demo shop, every
step is recorded, and the findings are prioritized for human review.

## Run it locally

Backend (PowerShell, from `backend/`):

```powershell
pip install -r requirements-dev.txt
playwright install chromium
copy .env.example .env      # optional: LLM keys; leave Supabase empty to use local files
uvicorn app.main:app --port 8000
```

Frontend (second terminal, from `frontend/`; Node 20.19 or newer):

```powershell
npm install
npm run dev                 # http://localhost:5173
```

Without LLM keys, choose **Mock script** when starting a run. If the server has `RUN_TOKEN` set, enter it
under **Settings**.

## Demo walk-through

1. **Projects**: create a project, then **Start test run**: journey *Buy a product*, demo shop v1, three twins.
2. Watch progress, open **Replay**, then **Review findings**: accept or reject.
3. **Digital twins**: accept observations. Later LLM runs receive them as history.
4. Start the same run on demo shop **v2**, then **Compare** the two runs.
5. **Analytics and heatmap** shows where participants stopped. Export the report from the run page.

Mock runs follow a script. They show the workflow, not how a person or an LLM would behave.

## Test

```powershell
cd frontend; npm run build      # also type-checks
cd ../backend; python -m pytest -q tests
```

The browser test of the frontend is skipped until the frontend is built.

## Documents

- [STATUS.md](STATUS.md): what is verified and what is next
- [docs/IMPLEMENTATION_PLAN.md](docs/IMPLEMENTATION_PLAN.md): phases
- [docs/FEATURE_IMPLEMENTATION_MATRIX.md](docs/FEATURE_IMPLEMENTATION_MATRIX.md): status of every feature
- [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md), [docs/BEHAVIOURAL_INTELLIGENCE.md](docs/BEHAVIOURAL_INTELLIGENCE.md): design
- [instruction.md](instruction.md): context and deployment
- [decision.md](decision.md): decision log
