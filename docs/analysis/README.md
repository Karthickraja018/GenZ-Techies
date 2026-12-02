# PersonaPilot: technical analysis

Commit `abc4004`, analysed 2026-12-02 by reading the source, building the frontend, running the test suite and
reproducing suspected defects. **The same day, the 33 items of [06-improvements.md](06-improvements.md) were worked on;**
the documents describe the code as it is after those changes, and each item there says what was done and what is left.

## What the application is

PersonaPilot runs simulated users (preset personas or versioned "digital twins") through a web journey in a real
browser. A language model chooses each action; every step is recorded with screenshots and network evidence. A model
then writes prioritized UX and accessibility findings, which people review, group, track as known issues, export and
compare across versions.

Stack: React and TypeScript single-page app, FastAPI backend with an in-process worker, Playwright, Gemini and Groq
through one gateway, Supabase or local files.

## Assessment

| Question | Answer |
|---|---|
| Is the product built? | Largely. All main modules exist in backend and frontend; the gaps are listed per feature |
| Does it build and pass tests? | Build passes. 212 tests passed, none failed (about 12 minutes, including the long browser test); `ruff` and `mypy` have not been run |
| Is it ready for a public deployment? | **Closer, not proven.** The reproduced private-network bypass is closed, sign-up and the server's keys are locked down, and the data layer pages and filters. It has still never run on Render, Vercel, a real Supabase project or a real Jira site |
| Are the findings accurate? | Measured once with real models (see [06-improvements.md](06-improvements.md#eng-01)): on v1 3 of 5 planted problems found, 75 % of findings matched one; on v2 one finding still matched a planted problem. One pass, so no spread |
| Is it deployed? | No |

## Strengths

- Clear boundaries: one model gateway, one storage interface, one frontend network module.
- Evidence first: every finding cites recorded steps, and replies citing unknown steps are rejected.
- Tool failures are separated from user problems (`error` outcome).
- Runs freeze journey, participants, history and briefing, so they can be explained later.
- Human control: review history, validated twin history, approved evolution, immutable versions.
- Careful basics: hashed passwords and tokens, encrypted keys, redacted telemetry, safe CSV and PDF export.
- Works within free-tier limits: key rotation, pacing, token budget, screenshot economy.

## The first six, as they stand

| Id | Item | Status |
|---|---|---|
| SEC-01 | Redirects and WebSockets got past the private-network guard (reproduced) | Fixed: filtering proxy, regression tests |
| SEC-02 | Any sign-up could spend the server's LLM keys | Fixed |
| BUG-01 | A removed member could never get back in (reproduced) | Fixed |
| BUG-02 | Unrelated runs counted as proof that a known issue is gone (reproduced) | Fixed |
| SCL-01 | Newest records likely disappear beyond 1,000 rows on Supabase | Partly fixed: paging, filters, migration 006; not tried on a real project |
| ENG-01 | Finding quality was unmeasured | Partly fixed: tool improved and run once (see above) |

What is still open or only partly done is the table in [06-improvements.md](06-improvements.md#where-things-stand).

## Documents

| File | Contents |
|---|---|
| [01-implementation-status.md](01-implementation-status.md) | Requirements, features by module, screens, tests, what was verified |
| [02-architecture.md](02-architecture.md) | Context, deployment, components, frontend, engine, AI gateway, security, configuration, limits |
| [03-flows.md](03-flows.md) | 25 flows with sequence, flow and state diagrams |
| [04-data-model.md](04-data-model.md) | ER diagrams (physical and logical), tables, record kinds, documents |
| [05-api-reference.md](05-api-reference.md) | All 96 operations with roles, inputs, outputs and errors |
| [openapi.json](openapi.json) | OpenAPI specification generated from the code |
| [06-improvements.md](06-improvements.md) | 33 improvements with evidence, fixes and their status |

Diagrams use Mermaid. GitHub renders them; VS Code needs Markdown preview with Mermaid support.
