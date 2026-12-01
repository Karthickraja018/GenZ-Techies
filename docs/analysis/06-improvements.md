# Areas of improvement

33 items from a review of commit `abc4004` on 2026-12-02.

**How confident:** *Reproduced* = triggered with a script or test run against the code. *Code* = established by reading
the code, not executed. *Inferred* = depends on an external setting that was not checked.

**Effort** (estimate): S under a day, M one to three days, L longer.

## Summary

| Id | Severity | Title | Confidence | Effort |
|---|---|---|---|---|
| [SEC-01](#sec-01) | **Critical** | Private-network protection can be bypassed | Reproduced | M |
| [SEC-02](#sec-02) | High | Anyone who signs up can use the server's LLM keys and browser | Code | S |
| [BUG-01](#bug-01) | High | A removed member is permanently locked out | Reproduced | S |
| [BUG-02](#bug-02) | High | Known issues are marked "not observed" by unrelated runs | Reproduced | S |
| [SCL-01](#scl-01) | High | Record lists are likely truncated at 1,000 rows on Supabase | Inferred | M |
| [ENG-01](#eng-01) | High | Finding quality has never been measured | Code | M |
| [SEC-03](#sec-03) | Medium | The participant is not confined to the tested site | Code | S |
| [SEC-04](#sec-04) | Medium | Sessions survive password changes and are never purged | Reproduced | S |
| [SEC-05](#sec-05) | Medium | Sign-in and sign-up abuse protection is weak | Code | M |
| [BUG-03](#bug-03) | Medium | Cancel during analysis is silently ignored | Reproduced | S |
| [BUG-04](#bug-04) | Medium | One failure can discard a participant or a whole run | Reproduced (screenshot), code | M |
| [BUG-05](#bug-05) | Medium | Report evidence links do not work and reports have no images | Code | M |
| [BUG-06](#bug-06) | Medium | Jira export creates duplicates | Code | S |
| [SCL-02](#scl-02) | Medium | No uniqueness or concurrency control on records | Code | M |
| [SCL-03](#scl-03) | Medium | Read paths scan everything | Code, earlier measurements | L |
| [SCL-04](#scl-04) | Medium | Single-process design limits throughput and isolation | Code | L |
| [SCL-05](#scl-05) | Medium | Parallel analysis can exceed free-tier limits and time out | Code | S |
| [FID-01](#fid-01) | Medium | The participant sees and operates real sites only partly | Code | L |
| [FID-02](#fid-02) | Medium | Accessibility coverage depends entirely on the model | Code | M |
| [ENG-02](#eng-02) | Medium | Never deployed; database migrations are manual | Project status file | M |
| [ENG-03](#eng-03) | Medium | No CI, no Python lint or types, no frontend unit tests, flaky tests | Reproduced (flaky) | M |
| [ENG-04](#eng-04) | Medium | No metrics, data retention or deletion | Code | M |
| [SEC-06](#sec-06) | Low | Hardening items | Code | S |
| [SEC-07](#sec-07) | Low | A viewer can trigger model calls through a GET | Code | S |
| [BUG-07](#bug-07) | Low | "Expected max pages" does nothing | Code | S |
| [BUG-08](#bug-08) | Low | Analytics can only filter versions v1 and v2 | Code | S |
| [BUG-09](#bug-09) | Low | Cancelled runs appear as "Run failed" | Reproduced | S |
| [BUG-10](#bug-10) | Low | Demo order endpoint: server error and unbounded memory | Reproduced (error), code | S |
| [BUG-11](#bug-11) | Low | Environment ids derived from names can break | Code | S |
| [BUG-12](#bug-12) | Low | Twin ids are shared across workspaces | Code | S |
| [SCL-06](#scl-06) | Low | Re-analysis is synchronous and has no screen | Code | M |
| [ENG-05](#eng-05) | Low | Documents contradict the code | Code | S |
| [ENG-06](#eng-06) | Low | Unused code, undocumented settings, repository clutter | Code | S |

## Suggested order

1. **Before any public deployment:** SEC-01, SEC-02, BUG-01, SCL-01.
2. **Before the next demo:** BUG-02, BUG-03, BUG-04, ENG-01.
3. **Hardening:** SEC-03 to SEC-05, SCL-02, SCL-05, ENG-02, ENG-03.
4. **Product depth:** FID-01, FID-02, BUG-05, BUG-06, SCL-03, SCL-04, ENG-04.
5. **Cleanup:** the Low items.

---

## Security

### SEC-01
**Private-network protection can be bypassed.** Critical, reproduced.

- **Where:** [agent.py:169-177](../../backend/app/agent/agent.py#L169-L177),
  [security.py:172-194](../../backend/app/security.py#L172-L194).
- **Problem:** external runs vet requests with a Playwright route handler. Playwright calls it only for the first URL
  of a redirect chain, and it does not see WebSocket connections. In the reproduction (the real `run_persona` and
  `HostGuard`, two local servers, one treated as private):

  | Path | Reached the blocked host |
  |---|---|
  | Direct sub-resource | No (blocked correctly) |
  | Start page that redirects | **Yes**, and the participant received the private page's text |
  | Sub-resource that redirects | **Yes** |
  | WebSocket | **Yes** |

- **Why preflight is not enough:** it checks only the start page, with its own user agent, before the run. Later
  navigations, or a server that answers the browser differently, are not covered.
- **Impact:** on a public server, a signed-up user could make the browser read internal addresses and see the content
  in screenshots and page text.
- **Fix:** send all browser traffic through a filtering forward proxy that resolves each host, rejects non-public
  addresses and connects to the checked address (this also closes DNS rebinding; make sure loopback is not bypassed).
  Create contexts with service workers blocked. Add network egress rules where the host allows. Add redirect and
  WebSocket regression tests. Until then, do not allow external targets on a public server.
- **Also update:** decision 51 and [STATUS.md](../../STATUS.md) say every redirect and request is re-checked.

### SEC-02
**Anyone who signs up can use the server's LLM keys and browser.** High.

- **Where:** [gateway.py:93-102](../../backend/app/llm/gateway.py#L93-L102),
  [auth.py:160-183](../../backend/app/api/auth.py#L160-L183), [render.yaml](../../render.yaml) (`ALLOW_SIGNUP=1`).
- **Problem:** sign-up is open by default, every workspace falls back to the server's keys, and there is no
  per-workspace quota. On a fresh server the first visitor also becomes owner of `default`.
- **Fix:** default `ALLOW_SIGNUP` to `0` after the first account (or require a bootstrap code), make server keys
  opt-in per workspace, and add per-workspace run and token limits. This also contains SEC-01.

### SEC-03
**The participant is not confined to the tested site.** Medium.

- **Where:** [agent.py:98-130](../../backend/app/agent/agent.py#L98-L130); `same_origin` in
  [targets.py:287](../../backend/app/api/targets.py#L287) is never called.
- **Problem:** a click can follow a link anywhere, and the participant may type journey test data there. Page text can
  also try to steer the model (the prompt says to ignore instructions, which is not a control). Screenshots, page text
  and test data are sent to third-party models.
- **Fix:** restrict navigation to the environment's origin plus an allow-list, stop the session when it leaves, warn
  in the journey form that test data is shared with the model, and offer masking of chosen elements.

### SEC-04
**Sessions survive password changes and are never purged.** Medium, reproduced.

- **Where:** [auth.py:224-239](../../backend/app/api/auth.py#L224-L239),
  [auth.py:203-210](../../backend/app/api/auth.py#L203-L210).
- **Problem:** after a password change another session still answers `200`. Logout only sets the expiry to 0, and
  expired sessions are kept forever.
- **Fix:** revoke other sessions on password change, delete on logout, purge expired sessions on a schedule.

### SEC-05
**Sign-in and sign-up abuse protection is weak.** Medium.

- **Where:** [auth.py:186-200](../../backend/app/api/auth.py#L186-L200).
- **Problem:** the limit is per email and in memory, so anyone can lock a known user out, and it resets on restart.
  There is no limit by address and none on sign-up. A `409` on sign-up and a faster failure for unknown emails reveal
  which accounts exist.
- **Fix:** limit by email and client address with backoff, store counters centrally, hash a dummy password for unknown
  users, rate-limit sign-up.

### SEC-06
**Hardening.** Low.

- Session token in `localStorage` ([api.ts](../../frontend/src/api.ts)); no content security policy or security
  headers.
- `/docs` and `/openapi.json` are public.
- The invitation code is a query parameter, so it can appear in access logs
  ([auth.py:314-315](../../backend/app/api/auth.py#L314-L315)).
- A reviewer name can be set freely by the client; the true user id is stored, but the name is what is shown.
- Secret encryption is a custom construction; a standard authenticated cipher is easier to audit.

### SEC-07
**A viewer can trigger model calls through a GET.** Low.
[clusters.py:42-50](../../backend/app/api/clusters.py#L42-L50) builds missing clusters inside `GET`, for any member.
Return "not built" and leave building to the writer-only `POST`.

## Correctness

### BUG-01
**A removed member is permanently locked out.** High, reproduced.

- **Where:** [auth.py:84-85](../../backend/app/api/auth.py#L84-L85),
  [session.tsx:31-46](../../frontend/src/session.tsx#L31-L46).
- **Observed** after removing a user from their only workspace:

  | Action | Status |
  |---|---|
  | Sign in | 200 |
  | `GET /api/auth/me` | 403 |
  | Join with a new invitation | 403 |
  | Create a workspace | 403 |
  | Register again | 409 |

- In the app (from the code) the sign-in screen simply returns, with no message.
- **Fix:** add an identity dependency that does not require a membership and use it for `me`, join and create
  workspace; show a "you have no workspace" screen.

### BUG-02
**Known issues are marked "not observed" by unrelated runs.** High, reproduced.

- **Where:** [knowledge.py:145-146](../../backend/app/knowledge.py#L145-L146),
  [knowledge.py:167-178](../../backend/app/knowledge.py#L167-L178).
- **Problem:** issues are filtered by project (and application when set) but not by journey, and not by whether any
  participant reached the page. A sign-up issue was marked absent by a "buy" run. The API then accepts that run as
  proof that the issue is verified fixed. Re-analysis appends duplicate entries, and an old "absent" entry stays even
  if the new report finds the issue.
- **Fix:** record absence only for the same journey and application when a participant reached the issue's page and the
  run was not partial; replace this run's entries instead of appending.

### BUG-03
**Cancel during analysis is silently ignored.** Medium, reproduced: the run ended `done` with
`cancel_requested: true`. [routes.py:225-226](../../backend/app/api/routes.py#L225-L226) accepts the request, but
[pipeline.py:183-196](../../backend/app/pipeline.py#L183-L196) checks it only before analysis. Check between analysis
phases, or answer `409`.

### BUG-04
**One failure can discard a participant or a whole run.** Medium.

- A screenshot timeout ends the participant with `error`
  ([agent.py:149-152](../../backend/app/agent/agent.py#L149-L152)). This caused both test failures seen.
- A storage error outside the agent loop, for any participant, fails the run
  ([pipeline.py:98-104](../../backend/app/pipeline.py#L98-L104)).
- Hitting `RUN_TIMEOUT_S` fails the run without analysing the evidence already collected
  ([pipeline.py:178-181](../../backend/app/pipeline.py#L178-L181)).
- **Fix:** retry the screenshot once and continue without it; isolate participant failures; on timeout, analyse what
  was recorded and mark the report partial.

### BUG-05
**Report evidence links do not work and reports have no images.** Medium.
[report.py:78-89](../../backend/app/findings/report.py#L78-L89) writes relative, unsigned `/screenshots/...` paths,
which a reader cannot open. Embed small thumbnails in the PDF and use absolute app links.

### BUG-06
**Jira export creates duplicates.** Medium.
[clusters.py:208-230](../../backend/app/api/clusters.py#L208-L230) stores ticket keys only in the audit text. Save the
key on the review record, show it, and skip or update on re-export.

### BUG-07
**"Expected max pages" does nothing.** Low. The field is validated, stored and shown (the screen implies an
"excessive-steps check", [Journeys.tsx:128](../../frontend/src/pages/Journeys.tsx#L128)) but no backend code reads it.
Add it to the analysis evidence or remove it.

### BUG-08
**Analytics can only filter versions v1 and v2.** Low.
[Analytics.tsx:51](../../frontend/src/pages/Analytics.tsx#L51) hard-codes the list, so application builds cannot be
selected. Return the available versions from `/api/analytics`.

### BUG-09
**Cancelled runs appear as "Run failed".** Low, reproduced.
[insights.py:109-111](../../backend/app/insights.py#L109-L111).

### BUG-10
**Demo order endpoint.** Low. A non-numeric `delay_ms` returns HTTP 500
([demo_api.py:50](../../backend/app/demo_api.py#L50)); the idempotency-key map grows without bound
([demo_api.py:35](../../backend/app/demo_api.py#L35)); the endpoint is public.

### BUG-11
**Environment ids derived from names.** Low.
[targets.py:143-148](../../backend/app/api/targets.py#L143-L148): a name containing `/` makes the check endpoint
unreachable, and "qa 1" and "qa-1" get the same id. Use generated ids.

### BUG-12
**Twin ids are shared across workspaces.** Low. A user can create a twin with another workspace's preset id
(`<workspace>_first_time`), which then cannot be created there; a `409` also reveals that an id exists. Scope ids by
workspace.

## Data, scale and performance

### SCL-01
**Record lists are likely truncated at 1,000 rows on Supabase.** High, inferred.

- **Where:** [supabase.py:227-232](../../backend/app/store/supabase.py#L227-L232) requests a whole kind with no range,
  oldest first.
- **Problem:** Supabase's API returns at most "Max rows" per request (1,000 by default; check the project setting).
  Past that, the **newest** rows are silently missing: new users could not sign in, the activity log would stop
  showing new events, and knowledge and application lists would be cut off. Audit grows fastest.
- **Fix:** filter in the query (workspace, email, project), page through results, and add real tables for the main
  entities.

### SCL-02
**No uniqueness or concurrency control.** Medium. Email, project name and invitation use are checked in code and then
written, and workspace and knowledge documents are read, changed and saved whole. Concurrent requests can create
duplicate accounts, use an invitation twice or lose an edit. Add unique indexes and a version column.

### SCL-03
**Read paths scan everything.** Medium. Many endpoints load up to 1,000 runs with their full request snapshots and
filter in Python; the dashboard makes three reads per twin; replay returns all evidence every 2 s. The earlier
[demo report](../DEMO_REPORT.md) measured screens up to 21 s before caching fixes and up to 4 s after. Filter and
select columns in the database, paginate, and send replay changes only.

### SCL-04
**Single-process limits.** Medium.

- One run at a time for all users; the limit of 3 active runs is shared by every workspace
  ([routes.py:173-174](../../backend/app/api/routes.py#L173-L174)) and is not atomic.
- Rate limits, cooldowns and sign-in counters are in memory.
- Each PDF export starts another Chromium inside the API process, a memory risk on 512 MB.
- **Fix:** separate worker service, shared limiter state, per-workspace queue limits, a queue or cache for PDFs.

### SCL-05
**Parallel analysis can time out.** Medium.
[engine.py:400-452](../../backend/app/findings/engine.py#L400-L452) starts all analyses and screenshot checks at once.
With about 8,000 tokens per minute, later calls can pass the 120 s deadline and be reported as failed or "not
checked". Limit concurrency by available budget, or give batch work a longer deadline.

### SCL-06
**Re-analysis is synchronous and has no screen.** Low.
[routes.py:384-398](../../backend/app/api/routes.py#L384-L398) runs the whole analysis inside the request, with no lock
against a second call, and it replaces the report. Queue it for the worker and add a button.

## Simulation fidelity

### FID-01
**The participant sees and operates real sites only partly.** Medium.
[observer.py:7-36](../../backend/app/agent/observer.py#L7-L36).

- Every matching element is sent, with no cap, so a large page can exceed small model limits.
- No iframes or shadow DOM. Clickable elements without a matching tag, role or `tabindex` are invisible, including to
  mouse users.
- Error detection relies on `.err`, `.error` and `[role=alert]`.
- Keyboard-only clicking focuses the element directly and presses Enter, and typing and selecting do not use keys, so
  tab order and focus traps are not tested. Zoom is CSS zoom.
- **Fix:** rank and cap elements by visibility, cover frames and shadow roots, detect click handlers, and move focus
  with real Tab presses.

### FID-02
**Accessibility coverage depends entirely on the model.** Medium. Decision 83 removed rule-based checks (axe, keyboard,
reflow). Contrast, labels and focus problems are now found only if a model notices them, and text-only fallbacks cannot
see the screen. The team could revisit this while keeping "findings come from the model": run axe and a Tab walk and
give the results to the analysis **as evidence**.

## Engineering

### ENG-01
**Finding quality has never been measured.** High.
[eval_findings.py](../../backend/eval/eval_findings.py) exists, and [STATUS.md](../../STATUS.md) records that it has not
been run. Tests use a fake model, so they cannot show that findings are correct. This is the largest product risk.
Run it on v1 and v2 several times, record recall, false-positive rate and agreement, and repeat after prompt or model
changes.

### ENG-02
**Never deployed; migrations are manual.** Medium. Render and Vercel are untested, and STATUS.md records that migration
005 was not applied on Supabase (so cancel returned 503). Add a migration runner or checklist, a start-up schema check,
and a staging deployment. Render does not generate `RUN_TOKEN`, although [instruction.md](../../instruction.md) says to
copy it.

### ENG-03
**No continuous integration or static checks.** Medium. No CI workflow, no Python linter or type checker, no frontend
unit tests, one large browser test, a suite of about 8.7 minutes and intermittent screenshot timeouts. Add CI (build,
fast tests, then browser tests), ruff and a type checker, and component tests for sign-in, run creation and review.

### ENG-04
**No metrics, retention or deletion.** Medium. Only logs and an audit trail; no request or run metrics. Runs,
screenshots, projects and accounts cannot be deleted. Add metrics, a retention policy and delete endpoints.

### ENG-05
**Documents contradict the code.** Low.

| Document | Says | Code |
|---|---|---|
| [FEATURE_IMPLEMENTATION_MATRIX.md](../FEATURE_IMPLEMENTATION_MATRIX.md) | Mock decisions, axe checks | Both removed |
| [ARCHITECTURE.md](../ARCHITECTURE.md) | Twins "backend only", 65 paths | Screens exist, 71 paths |
| [README.md](../../README.md) | Enter `RUN_TOKEN` under Settings | No such field |
| [demo-shop/README.md](../../demo-shop/README.md) | v2 "will be added" | v2 exists |
| Decision 51, STATUS.md risks | Redirects are re-checked | See SEC-01 |

### ENG-06
**Unused code, settings and files.** Low. `same_origin` and the `audit` role in
[llm.yaml](../../backend/llm.yaml) are unused; `CORS_ORIGIN_REGEX`, `SHOP_BASE_URL` and `RUNS_DIR` are missing from
[.env.example](../../backend/.env.example); presentations, a large image and a loose notes file sit in the repository
root.
