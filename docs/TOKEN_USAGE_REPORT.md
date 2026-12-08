# PersonaPilot Token Usage Report

PersonaPilot spends LLM tokens while simulating participants, analysing their sessions, checking findings against screenshots, and grouping findings. The app also spends tokens when a user asks AI to draft a twin or journey. In the two recorded checkout evaluations on 2 December 2026, run usage was **57,535** and **84,495 tokens**. Session analysis was the largest use in the first run, and participant decisions were the largest in the second. The default **400,000-token run budget** controls which work the pipeline attempts as usage rises. [Evaluation results](analysis/eval-results.json#L31), [run budget](../backend/app/llm/ledger.py#L19)

## Where the application spends tokens

Input tokens come from system instructions, task text, and screenshots when attached. Output tokens come from the model's response. The gateway can retry invalid responses or move to another eligible model or key, so one application action can produce multiple provider attempts. The table shows the application's base output allowances. Some model configurations add a reasoning allowance. [Gateway](../backend/app/llm/gateway.py#L174), [model configuration](../backend/llm.yaml#L8)

| Feature | Gateway task | What the model processes | Base output allowance | Run usage coverage |
|---|---|---|---:|---|
| Participant decisions | `decide` | Persona or twin, journey goal, recent actions, current page, and up to one screenshot. Returns the next browser action. | 2,048 | Recorded per run. [Decision code](../backend/app/agent/deciders.py#L48) |
| Session analysis | `analyse` | Participant outcome, recorded steps, request and console evidence, earlier issues, and up to two screenshots. A second pass is enabled by default when the budget allows, with a preference for a different model. | 6,144 | Both passes appear in the same task total. [Analysis code](../backend/app/findings/engine.py#L215), [analysis passes](../backend/app/findings/engine.py#L388) |
| Finding consolidation and clustering | `write` | Candidate findings are merged where applicable. A separate call groups multiple saved findings into issue clusters. | 6,144 each | Both calls share one task total during a run or reanalysis. Grouping requested separately can persist the accepted reply's token total on the aggregation record. [Consolidation](../backend/app/findings/engine.py#L266), [clustering](../backend/app/aggregate.py#L79), [aggregation endpoint](../backend/app/api/clusters.py#L69) |
| Screenshot verification | `verify` | Checks a finding against one screenshot per request, for up to three participants per finding. Requires a model that can read the screenshot. | 512 | Recorded when verification runs. [Verification code](../backend/app/findings/engine.py#L309), [task configuration](../backend/llm.yaml#L211) |
| AI-assisted setup | `persona`, `journey` | Drafts a twin from a description or drafts a journey from a description and site scan. | 1,500 twin, 1,200 journey | Uses the shared gateway outside a run ledger. The endpoints return the draft and model name. [Twin generation](../backend/app/api/twins.py#L77), [journey generation](../backend/app/api/targets.py#L369) |

Reanalysis opens a fresh budget and starts from stored evidence. It can run analysis, consolidation, verification, and clustering without repeating browser sessions or participant decisions. The evaluation harness can also make a separate `write` call to judge matches against planted issues. Its reported run token totals come from the stored run sessions and exclude that judge call. [Reanalysis pipeline](../backend/app/pipeline.py#L201), [evaluation harness](../backend/eval/eval_findings.py#L67)

The server worker and the command-line runner use the same pipeline and ledger. The UX gate in the working tree uses that pipeline twice per comparison, once for the baseline and once for the candidate, with a separate ledger for each run in its local output directory. [Worker](../backend/app/worker.py#L18), [command-line runner](../backend/run_agent.py#L108), [UX gate](../backend/ux_gate.py#L61), [gate output store](../backend/ux_gate.py#L95)

## How the app controls token use

`RUN_TOKEN_BUDGET` is a server setting with a default of 400,000 and a minimum of 10,000. The new-run screens show the configured value. The thresholds below use cumulative recorded usage for the active run or reanalysis. [Budget settings](../backend/app/llm/ledger.py#L19), [status API](../backend/app/api/routes.py#L106), [new-run screen](../frontend/src/pages/NewRun.tsx#L217)

| Threshold | At the default budget | Effect |
|---|---:|---|
| 60% | 240,000 tokens | New participant decisions omit screenshots. |
| 75% | 300,000 tokens | Participants stop when they next request a decision. The pipeline retains the evidence they recorded. |
| 85% | 340,000 tokens | The pipeline skips further analysis passes and screenshot verification if the threshold has been reached when starting that work. |

The initial analysis, merge, and clustering remain eligible under the run budget. The gates use usage already recorded, and some work starts in batches, so in-flight work and final analysis can push the total beyond 400,000. Provider limits and availability can still prevent a call. [Budget gates](../backend/app/llm/ledger.py#L57), [participant stop handling](../backend/app/agent/agent.py#L330), [analysis scheduling](../backend/app/findings/engine.py#L404), [clustering in the pipeline](../backend/app/pipeline.py#L173)

- **Smaller prompts and screenshots.** Decision prompts keep a stable prefix for provider prompt caching, send the three most recent steps, and summarise older steps. When the same screen recurs, a previous model-generated screen note can replace the image. Screenshot resizing targets 768 pixels on the longest side for decisions and 1,024 for analysis and verification. [Prompt context](../backend/app/agent/context.py#L1), [screen-note reuse](../backend/app/agent/deciders.py#L48), [resizing](../backend/app/llm/images.py#L5)
- **Per-model request fitting and pacing.** The gateway estimates text from character count, adjusts it using usage reported by the model, and adds an allowance for each image and a typical reply. It drops images to fit a model's estimated capacity and skips a model if the request still exceeds capacity or required vision is unavailable. It paces requests per model and key at 80% of configured requests and tokens per minute, replacing estimates with reported totals when available. These limits are tracked in the server process. Providers may enforce quotas at the project, organization, or account level. [Request fitting](../backend/app/llm/gateway.py#L300), [reported usage](../backend/app/llm/gateway.py#L251), [limiter](../backend/app/llm/limiter.py#L1), [provider quota configuration](../backend/llm.yaml#L1)

## Recorded checkout usage

The 2 December 2026 evaluation contains one `buy` run on each demo shop version, with three participants per run. All three participants were blocked on v1 and completed the journey on v2. Shares use the recorded run total and are rounded independently. [Evaluation results](analysis/eval-results.json#L31)

| Task | Demo shop v1 | Demo shop v2 |
|---|---:|---:|
| Choosing actions | 16,049 (27.9%) | 51,336 (60.8%) |
| Writing findings | 25,164 (43.7%) | 29,122 (34.5%) |
| Merging and grouping | 3,796 (6.6%) | 1,288 (1.5%) |
| Checking findings against screenshots | 12,526 (21.8%) | 2,749 (3.3%) |
| **Total** | **57,535** | **84,495** |
| Provider attempts recorded | 28 | 51 |
| Provider errors recorded | 0 | 5 |
| Screenshot attachments counted | 24 | 24 |
| Cached input tokens reported | 0 | 256 |

The higher v2 total coincided with 40 recorded decision attempts versus 11 on v1. Verification accounted for more tokens on v1, with nine attempts versus two. A separate Groq-only comparison reported a drop from 1,457 to 1,230 tokens per decision, and from 84,894 to 53,147 total tokens. That comparison used one run per configuration and finished in 24 steps after the changes versus 51 before them. [Evaluation results](analysis/eval-results.json#L65), [Groq comparison](../STATUS.md#L30)

The 28 November 2026 demo reported about 256,000 tokens across 114 Gemini decisions in runs A–G. That demo used the earlier pipeline, when findings were generated by rules. [Historical demo report](DEMO_REPORT.md#L35)

## What the usage figures capture

- **Run detail → AI usage** shows recorded tokens, budget share, attempts, provider-reported cache hits, and screenshots sent by task. The backend saves usage at the end of execution and retains the latest five ledger sessions per run, including reanalyses. The workspace-scoped `GET /api/runs/{run_id}/llm-usage` endpoint returns summaries and screen notes. Each stored session retains up to 600 attempt entries with model, input, output, cache, image count, and timing. Beyond that point, the total can continue to grow while the task breakdown stays bounded. [Run detail](../frontend/src/pages/RunDetail.tsx#L276), [usage API](../backend/app/api/routes.py#L459), [ledger storage](../backend/app/llm/ledger.py#L39), [pipeline save](../backend/app/pipeline.py#L275)
- **Provider-reported usage** is the basis of the ledger. It uses the provider's total when available and otherwise adds reported input and output. A response with usage can count even if the app rejects its content and retries. Provider errors are recorded separately, without reported token counts in this path. The ledger's failure count reflects those errors. Cached input is tracked alongside total usage without being subtracted. [Attempt accounting](../backend/app/llm/gateway.py#L227), [ledger totals](../backend/app/llm/ledger.py#L48), [provider adapters](../backend/app/llm/providers)
- **AI providers** shows configured model limits and per-key request activity since server start. Run usage covers the associated pipeline work, while drafts and separate aggregation requests follow the coverage in the table above. The recorded figures are historical token counts. A live workspace-wide total and provider invoice amounts are outside the available measurements. [Provider setup API](../backend/app/api/llm.py#L76), [per-key state](../backend/app/llm/gateway.py#L146), [recorded evaluation](analysis/eval-results.json#L2)

## Other tokens in PersonaPilot

- **Access and integration credentials.** The frontend sends a session bearer token for authenticated requests. The backend stores hashes of session tokens and invitation codes. `RUN_TOKEN` is an optional service credential sent through `X-Run-Token`. Provider API keys and the Jira integration token authorize calls to their respective services. [Frontend authentication](../frontend/src/api.ts#L80), [session and service authentication](../backend/app/api/auth.py#L95), [credential hashing](../backend/app/security.py#L50), [provider keys](../backend/app/llm_keys.py#L1), [Jira integration](../backend/app/integrations.py#L1)
- **Design tokens.** CSS variables provide shared colours, typography, spacing, control sizes, and motion across the React interface. [Design tokens](../frontend/src/styles/tokens.css#L1), [style imports](../frontend/src/styles/index.css#L1)
