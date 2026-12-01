# Live demo report, 2026-11-28

> **Historical.** Written before 2026-12-01, when findings were detected by rules. Findings now come from the LLM
> only, so the finding counts and rule names below no longer apply.

Real LLM, real browser, history stored in Supabase (workspace **Live Demo**, project **Checkout: live LLM demo**),
run on one Windows machine against the local demo shop. Everything below was measured in this session; small samples
are marked as such.

## Result

- The core loop works end to end on the real services: 8 runs, 156 findings, no invalid model decisions.
- On the fixed shop (v2) all 3 twins completed checkout with 0 findings. On the flawed shop (v1) only 1 of 15 twin
  sessions completed.
- Screens were slow (up to 21 s). The fixes bring most under 3 s.
- Cancelling a run **fails on Supabase** until migration 005 is applied.

## Runs

Reviews and observation decisions in this workspace were made by an AI assistant and are labelled
"Claude (AI assistant, demo review)". They are not human validation. State at the end: 15 findings accepted,
3 rejected, 138 pending.

| Run | Shop, journey | Outcome | Time | Findings | Model decisions |
|---|---|---|---|---|---|
| A first session | v1 buy | 2 blocked, 1 abandoned | 81 s | 20 | 13 |
| B with twin history | v1 buy | 2 blocked, 1 abandoned | 80 s | 19 | 10 |
| C baseline, no history | v1 buy | 2 blocked, 1 abandoned | 207 s | 41 | 36 |
| D fixed shop | v2 buy | **3 completed** | 177 s | 0 | 33 |
| E sign-up (personas) | v1 register | **3 completed** | 79 s | 11 | 12 |
| F external site | example.com, custom journey | 1 completed | 17 s | 6 | 1 |
| G meant to be cancelled | v1 buy | cancel failed; 3 blocked | 96 s | 18 | 9 |
| H Groq only | v1 buy | 1 completed, 1 blocked, 1 abandoned | 286 s | 41 | 35 |

## LLM

| Item | Measured |
|---|---|
| Runs A to G | All 114 decisions on `gemini-3.5-flash-lite`, about 256,000 tokens; no rate limit was reached |
| Time from screenshot to action (median per run) | 1.6 to 3.0 s |
| Groq failover (run H, Gemini removed from the chain) | 35 decisions: `gpt-oss-120b` 15, `gpt-oss-20b` 12, `qwen3.8-27b` 8; 0 invalid; slower (286 s) because of Groq's per-minute token limits |
| Twin drafted from a description | Worked (5 s including the request) |

- Automatic fallback order for decisions: Gemini 3.5 Flash Lite, Groq Qwen, Gemini 3.1 Flash Lite, Groq GPT-OSS
  120B, GPT-OSS 20B. A real quota exhaustion did not happen, so the switch on a live 429 is covered by unit tests only.
- The GPT-OSS models are text only: they decide without the screenshot, so visual problems can go unnoticed.
- `gemini-2.5-flash-lite` is refused for new users (HTTP 404) and is not used.

## What the twins found

10 of the 11 planted problems appeared in live runs.

| Planted problem | Found |
|---|---|
| P1 vague labels, P3 low contrast, P4 silent "+", P7 small targets, P8 unnamed button, P10 no focus outline | Yes |
| P5 long checkout with repeated address, P6 "Invalid input." | Yes (runs that reached checkout) |
| P9 coupon unreachable by keyboard | Yes (run H) |
| P11 slow order with duplicates | Partly: the missing feedback was measured; no twin pressed twice in time to create a duplicate order |
| P2 sign-up error that names no field | No: the twins filled the form correctly, so the error never appeared |

Worth showing in the demo: in run C the first-time twin gave up at the last step while the server **had** created the
order. The page gave no feedback for 2.5 s.

## Feature check

| Feature | Result |
|---|---|
| Accounts, invitations, roles | Works: viewer cannot write, member cannot invite, bad token refused |
| Replay, screenshots, network evidence | Works: run C has 36 steps and 50 network events |
| Findings review, notes, known issues | Works: the "+" issue went in progress, fixed, then verified against run D |
| Twin history and evolution | Works: 5 proposals after two sessions, 1 approved (version 2) |
| History versus baseline (B, C) | Runs and comparison work; **no conclusion** from one sample each |
| Knowledge briefing, search, summary, recurring issues | Works: run D received 8 briefing items |
| Issue clusters | Works: 41 findings into 25 groups with 1 model call; rebuild reused them |
| Compare v1 and v2 | Works: 41 findings only in v1, 0 only in v2 |
| Markdown, CSV, PDF export | Works, but slow on the old server code: 13 s, 3 s, 15 s |
| External application, preflight, custom journey | Works; private addresses are refused |
| Dashboard, analytics, heatmap, activity log | Works |
| Cancel a run | **Fails** (HTTP 503): the `runs.cancel_requested` column is missing |
| Jira export | Not tested: no Jira site |
| Deployment | Not tested |

## Speed

Old code against new code, same Supabase data, nothing else running, one pass per screen. One database round trip
from this machine takes roughly 0.3 s. A later UI redesign was added after these timings and is not included.

| Screen | Before (s) | After (s) |
|---|---|---|
| Findings (41) | 20.9 | 0.9 |
| Common issues | 15.4 | 1.6 |
| Project | 13.4 | 4.0 |
| Dashboard | 9.5 | 3.1 |
| Replay | 8.1 | 2.5 |
| Run detail | 6.4 | 2.0 |
| Twin detail | 6.5 | 1.2 |
| All findings | 6.0 | 1.8 |
| Analytics | 5.1 | 2.2 |
| Runs list | 4.0 | 0.8 |
| Returning to a screen already visited | 1.9 to 4.1 | 0.1 (previous answer shown, then refreshed) |

| API (median of 3) | Before (ms) | After (ms) |
|---|---|---|
| Clusters of a run | 11027 | 1604 |
| Project summary | 9116 | 3445 |
| Project search | 8400 | 2012 |
| Dashboard | 3878 | 2607 |
| Run findings | 2223 | 752 |
| Run list | 1837 | 735 |

Repeated calls in the "after" column benefit from the 15 s sign-in cache.

Causes: sign-in cost three round trips on every request; several lists were read one record at a time; the findings
screen made one request per finding; screenshot links changed every second, so the browser could not cache them.

## Fixed in this session

| Problem | Fix |
|---|---|
| Slow screens | Cached sign-in records, parallel reads, reused connections, remembered screen data, notes loaded on demand |
| Finding titles such as "Confusing 'None'", "''" and raw participant ids | Readable titles and names (runs A to G keep their old titles; names are corrected on screen) |
| False finding "'OK' does not work": the page moved on while the model was deciding | The action is skipped and marked as stale |
| Cancel on Supabase | Migration `005_cancel_requested.sql` and a test that compares written fields with the schema |
| Only two model lanes | Three fallback lanes |

## Still open

1. Apply migration 005, then restart the API so it loads the new code and model chain.
2. Cancel one run to confirm migration 005.
3. One unnamed button produces up to six findings (accessibility rule, no feedback, focus, size, model remark).
   Merging them by element would cut the noise.
4. For a live demo of completion use v2 or the sign-up journey; v1 buy usually ends at the product page.
5. Repeat the history and baseline sessions several times before claiming any effect.
6. Not tested: Jira, deployment on Render and Vercel, performance on the Render free plan.
