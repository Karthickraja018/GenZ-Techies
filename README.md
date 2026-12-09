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

A run needs an LLM API key (Gemini, Groq, OpenAI, Anthropic or OpenRouter): put it in `.env` or add it on the **AI providers**
page, where you can also choose which provider reads the screenshots first. There is no scripted or rule-based mode. `RUN_TOKEN` is an optional credential for scripts (header `X-Run-Token`), not something to enter in the app.

A new server lets the first visitor create the first account; after that sign-up is by invitation (set `ALLOW_SIGNUP=1` to open it, `BOOTSTRAP_CODE` to protect the first account). The server's own provider keys are used by the first account's workspace only (`SERVER_KEY_WORKSPACES`); every other workspace adds its own on the **AI providers** page.

## How findings are made

For each participant a vision model receives a compact digest of the recorded steps, requests and console messages
and up to two resized screenshots, and reports the problems that evidence shows, with severity, priority,
explanation and fix. When the run's token budget allows, each session is analysed a second time, preferably by
another model, and each finding shows in how many analyses it appeared. One call merges the same problem across
participants and analyses; a vision model then checks each finding against the screenshot it cites, and findings it
rejects stay listed as discarded. Code only checks that each finding cites steps that exist. If the model cannot be
reached, the run fails instead of showing substitute findings. The run page shows the tokens spent per task.

`python eval/eval_findings.py --live` (from `backend/`) scores findings against the planted problems of the demo shop.

## Release gate

[.github/workflows/ux-gate.yml](.github/workflows/ux-gate.yml) runs the *buy* journey on demo shop v2 twice for a pull
request that touches `demo-shop/`: as it is on the base branch and with the change. It comments with who can no longer
finish and any new critical or high findings that passed the screenshot check. Setup: add a provider key such as
`GEMINI_API_KEY` as a repository secret. It only warns until the repository variable `UX_GATE_BLOCK` is `1`.

To try it by hand (from `backend/`), copy `demo-shop/v2` to another folder, break something in the copy (for example,
add `return;` after `ev.preventDefault();` in `checkout3.html`) and run:

```powershell
python ux_gate.py --baseline ../demo-shop/v2 --candidate <the copy>
```

It covers the built-in demo shop only, not a deployed application yet.

## Demo walk-through

1. **Projects**: create a project, then **Start test run**: journey *Buy a product*, demo shop v1, three twins.
2. Watch progress, open **Replay**, then **Review findings**: accept or reject.
3. **Digital twins**: accept observations. Later runs receive them as history.
4. Start the same run on demo shop **v2**, then **Compare** the two runs.
5. **Analytics and heatmap** shows where participants stopped. Export the report from the run page.

## Summary, email and rerun

- **Run summary** card on every finished run (`GET /api/runs/{id}/summary`): verdict, completion, findings by priority,
  top issues, where participants stopped, change since the previous run. The web report view and the email read the same data.
- **Email**: set `MAIL_FROM` and `RESEND_API_KEY` or `SMTP_HOST` in `.env` (see `.env.example`), then add recipients under
  **Notifications** on the project page and press *Send test email*. Each run sends one email when it finishes or fails.
- **Quick rerun** (`POST /api/runs/{id}/rerun`): same journey and participants; the environment address, journey definition and
  twin versions are read afresh. Optionally name a new version and describe what was changed: the note becomes a fix note that
  participants receive as context. The rerun shows a **Fix verification** card (fixed, still present, new).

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
