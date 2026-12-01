# PersonaPilot: technical analysis

Commit `abc4004`, analysed 2026-12-02 by reading the source, building the frontend, running the test suite and
reproducing suspected defects.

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
| Does it build and pass tests? | Build passes. 126 tests passed and 2 failed intermittently on a screenshot timeout; that file passed when run alone |
| Is it ready for a public deployment? | **No.** The private-network protection can be bypassed, and open sign-up shares the server's keys |
| Are the findings accurate? | Unknown. The evaluation script has not been run |
| Is it deployed? | No |

## Strengths

- Clear boundaries: one model gateway, one storage interface, one frontend network module.
- Evidence first: every finding cites recorded steps, and replies citing unknown steps are rejected.
- Tool failures are separated from user problems (`error` outcome).
- Runs freeze journey, participants, history and briefing, so they can be explained later.
- Human control: review history, validated twin history, approved evolution, immutable versions.
- Careful basics: hashed passwords and tokens, encrypted keys, redacted telemetry, safe CSV and PDF export.
- Works within free-tier limits: key rotation, pacing, token budget, screenshot economy.

## Fix first

| Id | Item |
|---|---|
| SEC-01 | Redirects and WebSockets get past the private-network guard (reproduced) |
| SEC-02 | Any sign-up can spend the server's LLM keys |
| BUG-01 | A removed member can never get back in (reproduced) |
| BUG-02 | Unrelated runs count as proof that a known issue is gone (reproduced) |
| SCL-01 | Newest records likely disappear beyond 1,000 rows on Supabase |
| ENG-01 | Finding quality is unmeasured |

## Documents

| File | Contents |
|---|---|
| [01-implementation-status.md](01-implementation-status.md) | Requirements, features by module, screens, tests, what was verified |
| [02-architecture.md](02-architecture.md) | Context, deployment, components, frontend, engine, AI gateway, security, configuration, limits |
| [03-flows.md](03-flows.md) | 25 flows with sequence, flow and state diagrams |
| [04-data-model.md](04-data-model.md) | ER diagrams (physical and logical), tables, record kinds, documents |
| [05-api-reference.md](05-api-reference.md) | All 89 operations with roles, inputs, outputs and errors |
| [openapi.json](openapi.json) | OpenAPI specification generated from the code |
| [06-improvements.md](06-improvements.md) | 33 prioritized improvements with evidence and fixes |

Diagrams use Mermaid. GitHub renders them; VS Code needs Markdown preview with Mermaid support.
