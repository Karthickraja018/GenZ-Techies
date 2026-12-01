# Decision log

Newest entries go at the bottom. Add a row when you decide something that others need to know;
to change a decision, add a new row that names the one it replaces.

"Team" = decided by the project team. "Impl" = chosen during implementation; challenge it if you disagree.

| # | Date | By | Decision | Why |
|---|---|---|---|---|
| 1 | 2026-11-27 | Team | LLMs: Gemini and Groq free keys, models with image input | Cost; vision needed for UX judgement |
| 2 | 2026-11-27 | Team | Backend on Render **free** plan, frontend on Vercel, Supabase for data | Cost |
| 3 | 2026-11-27 | Team | Backend built and tested first, React frontend afterwards, in this repo | Stable API before UI |
| 4 | 2026-11-27 | Team | Live demo uses a real LLM | Demo credibility |
| 5 | 2026-11-27 | Team | Architecture must allow more providers and AI-generated personas, with common presets | Scale |
| 6 | 2026-11-27 | Team | Design saved in docs/ARCHITECTURE.md, decisions here, context in instruction.md | Shared reference |
| 7 | 2026-11-27 | Impl | Primary `gemini-3.5-flash-lite`, fallback Groq `qwen/qwen3.8-27b` | Both take images; `gemini-2.5-flash` shuts down 2026-12-01 |
| 8 | 2026-11-27 | Impl | One gateway; lanes and role chains in `llm.yaml`; adapters over plain `httpx` | New providers by config; no vendor SDKs |
| 9 | 2026-11-27 | Impl | Per-minute request and token pacing at 80% of limits; daily quotas handled on 429 | Avoid per-minute errors; daily counters can wait |
| 10 | 2026-11-27 | Impl | Replies validated with Pydantic after JSON mode; no provider-specific response schema | Works the same on every provider |
| 11 | 2026-11-27 | Impl | Groq `reasoning_effort: none` | Saves the 8K tokens-per-minute budget |
| 12 | 2026-11-27 | Impl | Screenshot sent to the LLM only on new page, error, or ineffective click | Token budget |
| 13 | 2026-11-27 | Impl | Playwright runner converted to async | One process serves the API while running browsers; allows concurrency later |
| 14 | 2026-11-27 | Impl | One persona at a time by default; one run at a time | 512 MB RAM |
| 15 | 2026-11-27 | Impl | In-process worker with a database queue (`SKIP LOCKED`, heartbeats) | No free background workers; can be split out later |
| 16 | 2026-11-27 | Impl | `Store` interface with local-file and Supabase versions; Supabase via REST | Work offline; no heavy client library |
| 17 | 2026-11-27 | Impl | Findings report stored as one JSON document; reviews in their own table | Smallest change; split into rows only if queried |
| 18 | 2026-11-27 | Impl | Screenshots are JPEG in a private bucket, served through the API | Smaller uploads; frontend needs no Supabase key |
| 19 | 2026-11-27 | Impl | Each step stores before and after screenshots | Evidence must match the step |
| 20 | 2026-11-27 | Impl | Success = URL plus a page condition; premature `finish` rejected | Leaving the page counted as success |
| 21 | 2026-11-27 | Impl | Outcome `error` for our own failures, excluded from journey findings | LLM outages must not look like UX problems |
| 22 | 2026-11-27 | Impl | Optional `RUN_TOKEN`; at most 3 active runs; persona IDs validated | Protect the free quota on a public URL |
| 23 | 2026-11-27 | Impl | API decider values are `llm` and `mock` (was `gemini`) | Provider-neutral |
| 24 | 2026-11-27 | Impl | Docker on `python:3.12-slim` with Playwright's headless shell; versions pinned | Browser always matches the library; smaller image |
| 25 | 2026-11-28 | Impl | Startup rejects a `postgresql://` URL or a publishable key in the Supabase settings | The app uses the HTTPS API and needs a key that can write |
| 26 | 2026-11-28 | Team | Implementation status lives in its own file, `STATUS.md`; instruction.md links to it | One place to update |
| 27 | 2026-11-28 | Team | Product direction: Behavioural Digital Twin testing platform; Behavioural Intelligence Engine inside the existing backend | See docs/BEHAVIOURAL_INTELLIGENCE.md |
| 28 | 2026-11-28 | Impl | Twin ids and times follow existing conventions (text, epoch seconds), not UUID/TIMESTAMPTZ | One convention across local and Supabase stores |
| 29 | 2026-11-28 | Impl | `personas` runs stay as before; history applies only to `twins` runs; presets keep their ids as twin ids | Backward compatibility |
| 30 | 2026-11-28 | Impl | Behavioural context is built once at run creation and stored in the snapshot | No queries during decisions; repeatable and auditable |
| 31 | 2026-11-28 | Impl | Mock-run observations never enter context or evolution | The mock script is not the twin's behaviour |
| 32 | 2026-11-28 | Impl | No `hesitation` observation | No reliable timing data |
| 33 | 2026-11-28 | Impl | Persona timeout now yields outcome `error` (replaces the earlier `abandoned`) | The timer includes LLM waiting |
| 34 | 2026-11-28 | Impl | Trait changes need accepted evidence from 2 or more runs and explicit approval; versions are append-only | Avoid silent or noise-driven drift |
| 35 | 2026-11-28 | Impl | Added proposal and run-comparison endpoints beyond the brief's list | Required by the evolution and comparison features |
| 36 | 2026-11-28 | Impl | No project or workspace tables | No tenancy exists; not needed for the demo |
| 37 | 2026-11-28 | Impl | A twin may not report a blocker on a page it has not tried in this session; stronger history wording | In a live test, accepted history made the twin quit without trying |
| 38 | 2026-11-28 | Team | Implement the v2 feature specification, backend and React frontend; plan in docs/IMPLEMENTATION_PLAN.md. This ends the wait for API approval before frontend work | Requested by the team |
| 39 | 2026-11-28 | Impl | Frontend: React, TypeScript, Vite and react-router in `frontend/`; plain CSS, no UI or chart library | Spec stack; small bundle |
| 40 | 2026-11-28 | Impl | Projects are JSON documents in one `records` table (replaces decision 36 for projects; workspaces still absent) | One table can also hold notes and clusters later |
| 41 | 2026-11-28 | Impl | A spec "campaign" is a run with an optional project | No change to the run lifecycle or queue |
| 42 | 2026-11-28 | Impl | Review decisions are appended to a history inside the review document; the API still accepts a rejection without a reason, the screen requires one | Keep audit history without a migration or breaking callers |
| 43 | 2026-11-28 | Impl | Applications and custom journeys wait until URL safety checks exist | The runner only handles the demo shop; arbitrary URLs risk server-side request forgery |
| 44 | 2026-11-28 | Impl | `demo-shop/v2` fixes the v1 flaws; v2 has no step-2 or step-4 checkout page | Real before/after comparison |
| 45 | 2026-11-28 | Impl | Dashboard findings cover the 25 newest finished runs, analytics the 50 newest matching runs | Bound the reads per request; stated on screen |
| 46 | 2026-11-28 | Team | Login and separate workspaces are required; testing external URLs is in scope | Answers to the open questions in docs/IMPLEMENTATION_PLAN.md |
| 47 | 2026-11-28 | Impl | Own accounts: scrypt password hashes, random session tokens stored only as hashes (7 days), roles owner/member/viewer, single-use invitation codes; no external identity provider | Standard library only; works with local files and Supabase alike |
| 48 | 2026-11-28 | Impl | The first account becomes owner of the `default` workspace, which holds data created before login existed; `RUN_TOKEN` stays as a service credential for that workspace (replaces decision 22's open reads) | Keeps existing data and scripts working |
| 49 | 2026-11-28 | Impl | Every read endpoint now requires sign-in; screenshots use signed links valid for one hour | `<img>` tags cannot send a bearer token |
| 50 | 2026-11-28 | Impl | Preset twins are copied per workspace (`<workspace>_<preset>`); the default workspace keeps the original ids | Twin evolution is per workspace; old ids unchanged |
| 51 | 2026-11-28 | Impl | External targets: http/https only, no credentials in URLs, every DNS answer must be public, and every browser request (redirects, subresources) is re-checked by a route guard; `ALLOW_PRIVATE_TARGETS=1` only for local demos | Server-side request forgery |
| 52 | 2026-11-28 | Impl | A run snapshots the journey definition and target; custom journeys are versioned records; preflight runs before queueing | Reproducibility; no LLM quota spent on a dead site |
| 53 | 2026-11-28 | Impl | Success for custom journeys: URL contains + optional page text + optional CSS selector; no user-supplied JavaScript | Arbitrary scripts would run in our browser |
| 54 | 2026-11-28 | Impl | Network evidence: Playwright events, document/xhr/fetch only, no headers, cookies or bodies, sensitive query values redacted; stored in the persona run record (no new tables) | Privacy; smallest change |
| 55 | 2026-11-28 | Impl | After each click the page is watched for 1.2 s (FEEDBACK_WINDOW_MS) for a visible change | Needed to measure missing or late feedback |
| 56 | 2026-11-28 | Impl | Demo shop v1 gets planted P8-P11 (unnamed button, unreachable coupon, no focus outline, slow double-submit); the demo backend counts orders per session for ground truth | Spec sections 8 and 15.8 |
| 57 | 2026-11-28 | Impl | Mock decider waits once before giving up | v2 shows a progress state while the order is placed |
| 58 | 2026-11-28 | Impl | Tester knowledge is one record kind (`knowledge`) with item types; reviews are read from reports, not copied; verified needs an absent-in run or explicit confirmation | Spec 15.2; HUMAN-09 |
| 59 | 2026-11-28 | Impl | Briefing: at most 10 items and 1800 characters, handoffs first, built once at run creation and stored with the run | Bounded and auditable context |
| 60 | 2026-11-28 | Impl | Clusters are deterministic (documented keys), with one optional LLM call per aggregation for mixed clusters; reuse when the input fingerprint is unchanged; reviews in separate records | AGG-10, AGG-13 |
| 61 | 2026-11-28 | Impl | A rejection needs a reason in the API too (was screen-only, decision 42) | FIND-06 |
| 62 | 2026-11-28 | Impl | PDF is printed from the Markdown report by headless Chromium; Jira tokens are encrypted with SECRET_KEY (HMAC-SHA256 stream cipher, encrypt-then-MAC) | No new dependencies |
| 63 | 2026-11-28 | Impl | Run status `cancelled` (migration 004); cancelled runs keep their steps and produce no report | EXEC-12 |
| 64 | 2026-11-28 | Impl | `backend/seed.py` seeds demo data by calling the app's own API in process and running real journeys, not by SQL inserts; mock decisions by default | Reports, screenshots and links stay consistent with the code; no LLM quota |
| 65 | 2026-11-28 | Team | UI work follows two project skills in `.claude/skills/`: Anthropic `frontend-design` (Apache 2.0, with its LICENSE) and Vercel `web-design-guidelines` (rules pinned to upstream commit 434b7f9, SHA-256 checked) | `npx skills add` failed on the team's machines; the copies in the repo work for everyone |
| 66 | 2026-11-28 | Impl | Typeface: Atkinson Hyperlegible Next and Mono, self-hosted through `@fontsource-variable` (no font CDN) | Built by the Braille Institute for low-vision readers, which suits an accessibility-testing tool; no third-party requests |
| 67 | 2026-11-28 | Impl | Palette: cool greys with one indigo accent (#3b44c4 light, #a4abff dark); badges are tinted fills with icon and word; the persona-trace illustration on the sign-in page is the only decorative element | One deliberate accent; status never depends on colour alone |
| 68 | 2026-11-28 | Impl | Sentence case for buttons and headings, not Vercel's Title Case | Vercel lists Title Case as its own brand choice; the frontend-design skill and the existing screens use sentence case |
| 69 | 2026-11-28 | Impl | Successful writes show a short toast (`useAction().run(task, message)`); errors stay inline next to the control | Errors belong where the fix is; confirmations should not interrupt |
| 70 | 2026-11-28 | Impl | Irreversible actions (cancel run, remove member) ask inline before acting; reversible ones (archive) do not | Guideline "confirm destructive actions" without modal dialogs or focus traps |
| 71 | 2026-11-28 | Impl | Loading placeholders and the top progress bar appear only after a short delay (150 ms and 250 ms); busy buttons keep their label and add a spinner | No flicker on fast answers or 2-second polling; buttons keep their accessible names |
| 72 | 2026-11-28 | Impl | A render crash shows a recovery card inside the screen; requests time out after 90 s; offline state and expired sessions are explained | Every failure says what happened and what to do next |
| 73 | 2026-11-28 | Impl | `seed_month.py` back-dates a month of activity by replacing `time.time`/`localtime`/`gmtime`/`strftime` in the seeding process, not by editing rows afterwards | Every timestamp (run ids, JSON fields, audit log, knowledge revisions) stays consistent and goes through the real API; nothing in the app changes |
| 74 | 2026-11-28 | Impl | Model chain: Gemini 3.5 Flash Lite, Groq Qwen, Gemini 3.1 Flash Lite, Groq GPT-OSS 120B and 20B; models that see the screenshot come before text-only ones | The run continues on another model or provider when a limit is reached |
| 75 | 2026-11-28 | Impl | `SupabaseStore` caches session, user and workspace records for 15 s; writes clear them at once | Every request paid three round trips of about 0.3 s. Changes made by another process show up within 15 s |
| 76 | 2026-11-28 | Impl | Screenshot link expiry is rounded up to a quarter hour | A stable URL lets the browser cache screenshots |
| 77 | 2026-11-28 | Impl | The UI shows the last answer for a screen while it refreshes; any write empties it; edit forms always load fresh | Returning to a screen is immediate without editing old data |
| 78 | 2026-11-28 | Impl | If the page changed while the model was deciding, a targeted action is skipped and recorded as stale | Our delay must not be reported as a broken control |
| 79 | 2026-11-28 | Impl | Migration 005 adds `runs.cancel_requested`; a test checks every written run field has a column | Cancel failed on Supabase while the local store hid it |
| 80 | 2026-11-28 | Impl | Demo videos come from `backend/record_demo.py`: Playwright records the real UI (sign-in through the API before recording, captions on screen, password only from `DEMO_PASSWORD`); videos go to `demo-recordings/`, not committed | No screen recorder on the machine; the same script records a live run or a fallback tour of an existing run |
| 81 | 2026-12-01 | Team | Several API keys per provider, added on the AI providers page; when a key reaches its limit the next one takes over. The page lists the supported vision models | Free-tier limits stop runs; keys can be changed without redeploying |
| 82 | 2026-12-01 | Impl | Keys belong to a workspace, only an owner changes them, and they are encrypted with SECRET_KEY in the `records` table (no migration) and never returned. Server environment keys stay as the last resort. Limits are tracked per key and model: 429 and 403 rest that key on that model, an invalid key rests it everywhere, other failures move to the next model | Workspaces stay isolated; existing deployments keep working; a server error would fail with every key |
| 83 | 2026-12-01 | Team | Findings come from the LLM only. Removed: rule detectors, template texts, rule-based severity and priority, axe, keyboard, reflow and error-link checks, the mock decider and the seed scripts | Requested: no script-based or static findings. Cost: automated accessibility coverage and offline demo runs are gone |
| 84 | 2026-12-01 | Impl | One analysis call per participant, one merge call, one grouping call. Code only validates replies (cited steps exist, each id used once). No model means a failed run, never substitute findings | Fits small per-minute token limits and keeps every finding tied to evidence |
| 85 | 2026-12-01 | Impl | The model says whether a finding is an earlier or known issue; it then reuses that issue's key | There are no rule names to match on |
| 86 | 2026-12-02 | Impl | The gateway fits each request to each model: screenshots are dropped until the estimate fits the model's per-minute budget, and a model that still cannot take it is skipped. Estimates are calibrated from reported usage | Groq's vision model answered 413 and the findings fell back to text-only models |
| 87 | 2026-12-02 | Impl | Screenshots are resized with Pillow (768 px for decisions, 1024 px for findings, JPEG 55) | An image costs far more tokens than text; small text must stay readable for findings |
| 88 | 2026-12-02 | Impl | Decision prompts put the per-session constant part first, keep the last 3 steps in full and summarise older ones without an LLM call; a vision model's note on a screen replaces the screenshot the next time any participant with the same zoom sees that screen | Fewer tokens per decision and prefix caching; no extra calls |
| 89 | 2026-12-02 | Impl | Each run has a token budget (`RUN_TOKEN_BUDGET`, default 400,000): screenshots stop at 60 %, decisions at 75 %, second opinions and checks at 85 %. The first analysis, merge and grouping are never refused | A run must always end with findings; free-tier quotas are shared by everything |
| 90 | 2026-12-02 | Impl | Each session is analysed twice when the budget allows, preferably by another model (`ANALYSE_SAMPLES`); each finding records in how many analyses it appeared. A vision model then checks each finding against the screenshot it cites (`VERIFY_FINDINGS`); dropped findings stay in the report | Two identical runs gave different findings; repeatability and grounding are now visible to the reviewer |
| 91 | 2026-12-02 | Impl | Merging and grouping prefer text models | Keeps the scarce vision quota for screenshots |
| 92 | 2026-12-02 | Impl | The evidence digest lists only the tested site's requests (other sites' successful requests are counted), shows page-load messages as step 1, and resends a long session in a compact form when no model can take the full one | A real store produced 282 ad and analytics requests in one session, and the session could not be analysed |
| 93 | 2026-12-02 | Impl | A step that sent no request to the site, kept its address and changed nothing visible is marked `no_effect` in the evidence; the analysis is told this means the control did not respond to that input | The model reported a keyboard-inoperable control as missing feedback |
| 94 | 2026-12-02 | Impl | The merge sees each participant's input (mouse or keyboard) and zoom and must not group disagreeing observations; the screenshot check runs per participant (up to 3) and removes participants whose own screenshot contradicts the finding | A merged finding was true for one participant and false for the other |
