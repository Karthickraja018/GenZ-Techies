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
