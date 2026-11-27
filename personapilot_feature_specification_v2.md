# PersonaPilot --- Product Feature Specification

**Document type:** Product requirements and implementation
specification\
**Product:** PersonaPilot\
**Primary users:** Software development agencies, QA agencies, UX and
accessibility reviewers\
**Project type:** Hackathon MVP with a clear path to a reusable product\
**Primary differentiator:** Persistent behavioural digital twins\
**Status:** Proposed feature baseline --- implementation status must be
verified against the repository

------------------------------------------------------------------------

## 1. Product objective

PersonaPilot is an AI-assisted UX testing platform. It executes browser
journeys using configurable user personas, records each interaction,
identifies usability and accessibility friction, and produces
evidence-backed findings for human review.

The differentiated capability is a **persistent behavioural digital
twin**: a reusable, versioned persona whose identity and configuration
persist across test sessions, while observations and validated
behavioural patterns accumulate separately over time.

PersonaPilot is intended to complement functional QA and human usability
research. Simulated behaviour must not be represented as verified human
behaviour.

### 1.1 Primary workflow

1.  Create or select a project and register an application environment.
2.  Select a journey and define its success conditions.
3.  Select at least three digital twins.
4.  Create a test campaign and start a run.
5.  Execute the journey through Playwright.
6.  Record actions, decisions, screenshots, outcomes and observations.
7.  Analyse usability and accessibility friction.
8.  Generate prioritized findings with evidence and suggested fixes.
9.  Allow a UX/QA reviewer to accept or reject findings and
    observations.
10. Reuse the same digital twins in a later run.
11. Compare results across application versions or sessions.

### 1.2 Mandatory hackathon requirements

  -----------------------------------------------------------------------
  ID                      Requirement             Acceptance summary
  ----------------------- ----------------------- -----------------------
  HACK-01                 Three personas complete At least three distinct
                          one journey             personas execute the
                                                  same demo journey;
                                                  outcomes are recorded
                                                  accurately

  HACK-02                 Step-by-step replay     Each recorded step can
                                                  be inspected with its
                                                  screenshot and action
                                                  details

  HACK-03                 Usability and           Findings cover relevant
                          accessibility findings  friction and
                                                  accessibility
                                                  categories, with
                                                  explanations and
                                                  evidence

  HACK-04                 Prioritized report      Findings include
                                                  severity, impact,
                                                  evidence and suggested
                                                  fixes

  HACK-05                 Human review            A reviewer can accept
                                                  or reject findings
  -----------------------------------------------------------------------

Bonus capabilities: - Before/after comparison of two application
versions. - Journey abandonment heatmap. - Export findings as Jira
tickets.

------------------------------------------------------------------------

## 2. Product principles and engineering constraints

### 2.1 Product principles

-   Evidence before explanation: findings must be grounded in recorded
    browser events, DOM information, screenshots or deterministic
    checks.
-   Separate observation from inference: measured events, inferred
    patterns and reviewer-validated knowledge must be distinguishable.
-   Persistent identity: a digital twin can be reused across projects
    and sessions without rewriting completed run history.
-   Controlled learning: pending or rejected observations must not be
    treated as established behavioural knowledge.
-   Human oversight: reviewers remain responsible for accepting findings
    and behavioural updates.
-   Reproducibility: every run records the persona snapshot, journey
    configuration, application version and execution events.
-   Honest reporting: do not claim full WCAG conformance or real-user
    outcomes from a limited synthetic test.

### 2.2 Existing technical constraints

Preserve the existing repository architecture unless inspection
identifies a concrete reason to change it.

-   Frontend: React + TypeScript + Vite; deployable to Vercel.
-   Backend: FastAPI; deployable to Render.
-   Browser automation: Playwright.
-   Persistence: Supabase PostgreSQL and existing local-file fallback.
-   LLM providers: Gemini and Groq through the existing `app/llm`
    gateway.
-   All persistence must use the existing `Store` interface.
-   All LLM calls must use the existing LLM gateway.
-   Preserve the existing queue worker and one-run-at-a-time execution
    model unless tests and resource measurements justify a change.
-   Do not introduce new microservices, a vector database or a graph
    database for the hackathon MVP.
-   Never expose Supabase secret/service-role keys or LLM keys in the
    frontend.
-   Do not commit `.env` files or credentials.
-   Preserve mock execution, CLI execution and existing API
    compatibility.
-   Run tests before merging or pushing changes.

### 2.3 Required implementation status labels

Use these labels in the feature matrix: - `EXISTS`: implemented and
verified by tests. - `PARTIAL`: some implementation exists, but
acceptance criteria are not met. - `MISSING`: not implemented. -
`BLOCKED`: cannot proceed because of a documented dependency. -
`DEFERRED`: intentionally excluded from the current release.

Do not mark a feature `EXISTS` based only on documentation or code
presence. Verify behaviour with tests.

------------------------------------------------------------------------

# 3. Feature catalogue

## Module M01 --- Dashboard

**Purpose:** Give an agency user a concise overview of projects, test
activity, findings and review work.

  ------------------------------------------------------------------------------
  ID              Feature         Description              Acceptance criteria
  --------------- --------------- ------------------------ ---------------------
  DASH-01         Overview        Display a summary of the Given a user with
                  dashboard       user's accessible        accessible projects,
                                  projects and recent      when the dashboard
                                  testing activity.        loads, then only
                                                           authorized project
                                                           data is shown and
                                                           totals match
                                                           persisted records.

  DASH-02         Project         Show project and         Counts are derived
                  statistics      registered-application   from persisted data
                                  counts.                  and update after
                                                           project/application
                                                           creation or archival.

  DASH-03         Run statistics  Show total, queued,      Each count matches
                                  running, completed,      run records;
                                  abandoned, blocked and   infrastructure errors
                                  failed/error runs using  are not counted as
                                  the system's actual      persona abandonment.
                                  status model.            

  DASH-04         Finding summary Show findings by         Severity and review
                                  severity and review      counts match findings
                                  status.                  returned by the
                                                           backend.

  DASH-05         Pending review  Show findings or         Selecting an item
                  queue           behavioural observations opens its
                                  awaiting reviewer        detail/review view;
                                  action.                  after review, it is
                                                           removed from the
                                                           pending count.

  DASH-06         Recent activity Show recent project,     Events are ordered by
                                  run, review and          timestamp and link to
                                  twin-version events      their associated
                                  where available.         records.

  DASH-07         Quick actions   Provide actions to       Each action navigates
                                  create a project, create to a functional
                                  a twin and start a       workflow; no inert
                                  campaign.                buttons are
                                                           displayed.

  DASH-08         Recent          Show recent campaigns    Campaign status is
                  campaigns       and their execution      derived from actual
                                  status.                  associated runs.

  DASH-09         Behavioural     Summarize recent         Every highlight links
                  highlights      accepted observations or to its source
                                  measured behaviour       observation/run and
                                  changes.                 is labelled as
                                                           measured or inferred.
  ------------------------------------------------------------------------------

## Module M02 --- Workspace, project and application management

**Purpose:** Organize agency work around client projects and target
applications.

  -------------------------------------------------------------------------
  ID               Feature          Description            Acceptance
                                                           criteria
  ---------------- ---------------- ---------------------- ----------------
  PROJ-01          Workspace        Provide an             Records are
                   identity         agency/workspace       scoped to the
                                    boundary for project   authenticated
                                    ownership.             workspace where
                                                           workspace
                                                           support exists;
                                                           users cannot
                                                           access another
                                                           workspace's
                                                           records.

  PROJ-02          Create project   Create a project with  Valid data
                                    name, description and  creates a
                                    optional client label. persisted
                                                           project; invalid
                                                           or duplicate
                                                           data returns a
                                                           clear validation
                                                           error.

  PROJ-03          Edit project     Update editable        Changes persist
                                    project metadata.      and do not alter
                                                           historical run
                                                           snapshots.

  PROJ-04          Archive project  Archive a project      Archived
                                    without deleting its   projects are
                                    run history.           excluded from
                                                           default active
                                                           lists but remain
                                                           accessible in
                                                           history.

  PROJ-05          Register         Store an application   URL is
                   application      name and target URL    validated; the
                                    for a project.         application is
                                                           associated with
                                                           the correct
                                                           project.

  PROJ-06          Environment      Register development,  Environment
                   management       staging or test        selection is
                                    environments and their explicit when
                                    base URLs.             starting a
                                                           campaign;
                                                           secrets are not
                                                           stored in plain
                                                           text.

  PROJ-07          Application      Store a version/build  Every run
                   version          identifier for each    records the
                                    tested application     selected version
                                    state.                 as an immutable
                                                           snapshot.

  PROJ-08          Project journey  Associate journeys     Only compatible
                   association      with a                 journeys can be
                                    project/application.   selected for
                                                           that
                                                           application.

  PROJ-09          Project history  List previous          History is
                                    campaigns and runs for ordered and each
                                    a project.             entry opens the
                                                           correct
                                                           run/report.

  PROJ-10          Application      Optionally check       A failed
                   availability     whether a target URL   preflight check
                   check            is reachable before a  explains the
                                    run.                   issue and
                                                           prevents
                                                           misleading UX
                                                           findings from
                                                           infrastructure
                                                           failure.
  -------------------------------------------------------------------------

## Module M03 --- Digital Twin and Persona Library

**Purpose:** Create and manage reusable, versioned behavioural profiles.

  ------------------------------------------------------------------------
  ID               Feature            Description      Acceptance criteria
  ---------------- ------------------ ---------------- -------------------
  TWIN-01          Twin library       List available   Results are
                                      digital twins    persisted,
                                      with name,       filterable and
                                      summary, source  scoped to the
                                      and status.      user's authorized
                                                       workspace.

  TWIN-02          Create twin        Create a twin    A valid profile is
                                      with identity,   saved and receives
                                      goals,           an initial
                                      abilities,       immutable version.
                                      behaviours and   
                                      browser          
                                      configuration.   

  TWIN-03          Preset twins       Provide starter  Presets can be
                                      profiles such as instantiated as
                                      Explorer,        reusable twins
                                      Accessibility    without changing
                                      Seeker and Quick existing preset
                                      Decider.         identifiers
                                                       unexpectedly.

  TWIN-04          Edit twin          Edit the current Editing creates a
                                      profile through  new version;
                                      a validated      previous versions
                                      form.            remain unchanged.

  TWIN-05          Duplicate twin     Create a new     The duplicate
                                      twin from an     receives a new
                                      existing         identity and does
                                      profile.         not share mutable
                                                       history with the
                                                       original.

  TWIN-06          Archive/activate   Make a twin      Archived twins
                   twin               unavailable or   cannot be selected
                                      available for    for new runs by
                                      new campaigns.   default; historical
                                                       runs remain
                                                       readable.

  TWIN-07          Goal configuration Define primary   Goals are stored in
                                      goals, secondary a validated schema
                                      goals and task   and included in the
                                      intent.          run snapshot.

  TWIN-08          Ability            Define technical Only supported
                   configuration      literacy,        attributes are
                                      reading needs    accepted;
                                      and supported    unsupported
                                      interaction      capabilities are
                                      abilities.       not represented as
                                                       implemented
                                                       behaviour.

  TWIN-09          Behaviour          Define reading,  Values are
                   configuration      exploration,     bounded/validated
                                      error-recovery   and supplied to the
                                      and decision     decision context.
                                      tendencies.      

  TWIN-10          Patience           Configure a      The parameter
                   configuration      patience         influences decision
                                      parameter.       context but does
                                                       not override hard
                                                       execution limits or
                                                       force a fixed
                                                       abandonment rule.

  TWIN-11          Browser            Configure        The runner applies
                   configuration      supported        supported settings;
                                      viewport, zoom   unsupported
                                      and              settings are
                                      keyboard-only    rejected or clearly
                                      behaviour.       marked unavailable.

  TWIN-12          Version history    List immutable   Each version can be
                                      versions and     inspected; no
                                      their change     operation silently
                                      reasons.         edits an existing
                                                       version.

  TWIN-13          Run reuse          Select the same  Each run stores a
                                      twin in multiple snapshot of the
                                      runs.            selected twin
                                                       version; subsequent
                                                       changes do not
                                                       alter earlier runs.

  TWIN-14          Twin detail        Display          All displayed
                                      identity,        history links to
                                      current traits,  source runs and is
                                      version history  clearly separated
                                      and linked       into raw, inferred
                                      observations.    and validated data.

  TWIN-15          Persona generation Optionally       Output is
                                      generate a draft schema-validated,
                                      profile from a   bounded, marked as
                                      user description a draft and
                                      using the        requires user
                                      existing LLM     confirmation before
                                      gateway.         saving.
  ------------------------------------------------------------------------

### 3.1 Minimum twin profile fields

The exact schema must be aligned with existing `personas.json` and
Pydantic models.

Suggested logical fields:

``` json
{
  "id": "twin_explorer",
  "name": "Explorer",
  "description": "A first-time user who explores unfamiliar interfaces",
  "goals": {
    "primary": ["complete_purchase"],
    "secondary": ["understand_product_details"]
  },
  "abilities": {
    "technical_literacy": "basic",
    "reading_preference": "detailed"
  },
  "behaviours": {
    "reading": "careful",
    "exploration": "high",
    "error_recovery": "moderate",
    "patience": 65
  },
  "browser": {
    "viewport": "supported-config",
    "zoom": 1.0,
    "keyboard_only": false
  }
}
```

This is illustrative. Use actual repository schemas and supported
browser settings.

## Module M04 --- Behavioural Intelligence Engine

**Purpose:** Record, organize and reuse behavioural knowledge across
test sessions.

  ------------------------------------------------------------------------
  ID               Feature          Description         Acceptance
                                                        criteria
  ---------------- ---------------- ------------------- ------------------
  BI-01            Raw event        Capture observable  Every stored
                   capture          browser actions and observation
                                    outcomes from       references real
                                    existing step       recorded events;
                                    records.            no unobserved
                                                        event is invented.

  BI-02            Episodic memory  Store what happened An episodic record
                                    in a specific       links to twin,
                                    run/session.        run, persona-run
                                                        and relevant
                                                        steps.

  BI-03            Behavioural      Infer patterns such Each inferred
                   pattern          as repeated retries pattern has
                   inference        or frequent         evidence
                                    exploration from    references, a
                                    measured events.    defined rule/model
                                                        and confidence;
                                                        inference is
                                                        distinguishable
                                                        from raw
                                                        measurement.

  BI-04            Validated        Make                Only accepted
                   learning memory  reviewer-accepted   observations are
                                    observations        included in the
                                    available to future persistent
                                    runs.               behavioural
                                                        context by
                                                        default.

  BI-05            Rejected         Exclude rejected    A rejected
                   observation      observations from   observation
                   handling         future decision     remains auditable
                                    context.            but is not
                                                        supplied as
                                                        accepted
                                                        knowledge.

  BI-06            Pending          Keep unreviewed     Pending
                   observation      observations        observations are
                   handling         separate from       visible for review
                                    validated           but are not
                                    knowledge.          presented to the
                                                        LLM as established
                                                        facts.

  BI-07            Behavioural      Calculate retry,    Calculations are
                   metrics          exploration,        deterministic,
                                    recovery,           documented,
                                    repeated-action and independently
                                    efficiency metrics. tested and handle
                                                        missing/zero
                                                        denominators.

  BI-08            Behavioural      Build a compact     Context is
                   context builder  context from the    bounded, relevant,
                                    twin snapshot and   traceable to
                                    relevant accepted   source
                                    history.            observations and
                                                        compatible with
                                                        existing token
                                                        limits.

  BI-09            Context-aware    Supply behavioural  A test proves
                   decisions        context to the      accepted history
                                    existing LLM        is passed to the
                                    decision prompt.    decision layer;
                                                        existing schema
                                                        validation and
                                                        page checks remain
                                                        active.

  BI-10            Graceful         Continue using the  Memory/database
                   fallback         existing persona    failure does not
                                    configuration if    crash a run;
                                    memory retrieval    fallback is logged
                                    fails.              and does not
                                                        fabricate history.

  BI-11            Confidence       Store confidence    Confidence is
                   tracking         for inferred        bounded and its
                                    observations.       meaning is
                                                        documented; it is
                                                        not presented as
                                                        statistical
                                                        certainty without
                                                        calibration.

  BI-12            Behaviour        Display measured    Timeline is
                   timeline         events and inferred chronologically
                                    patterns over time. ordered and
                                                        identifies the
                                                        source run and
                                                        validation state.

  BI-13            Twin evolution   Propose a change to Proposal shows old
                   proposal         behavioural         value, proposed
                                    estimates based on  value, evidence,
                                    accumulated         rationale and
                                    evidence.           confidence; it
                                                        does not mutate
                                                        the twin
                                                        automatically.

  BI-14            Approved         Create a new twin   A new immutable
                   evolution        version after an    version is created
                                    authorized reviewer transactionally;
                                    approves a proposed previous versions
                                    update.             remain unchanged.

  BI-15            Memory isolation Keep each twin's    No cross-twin or
                                    memory associated   cross-workspace
                                    with its own        history is
                                    identity and        returned without
                                    authorized          explicit
                                    workspace.          authorized
                                                        linking.

  BI-16            Memory retrieval Limit historical    Retrieval is
                   limits           context by          deterministic and
                                    relevance, recency  bounded; old
                                    and size.           observations do
                                                        not cause
                                                        unbounded prompt
                                                        growth.
  ------------------------------------------------------------------------

### 3.2 Memory categories

Keep these categories logically distinct:

1.  **Episodic memory:** what happened in one run.
2.  **Behavioural memory:** repeated patterns inferred from multiple
    observations.
3.  **Validated learning memory:** observations explicitly accepted by a
    reviewer.

Do not store the entire history in a single persona JSON field.

### 3.3 Behaviour metrics definitions

Define metrics from actual event semantics. Suggested initial
definitions:

  -----------------------------------------------------------------------
  Metric                  Suggested calculation   Notes
  ----------------------- ----------------------- -----------------------
  Retry frequency         Repeated eligible       Define how retries are
                          failed attempts /       identified; do not
                          eligible action         count unrelated
                          attempts                repeated clicks
                                                  automatically

  Exploration ratio       Exploratory navigation  Requires a defined task
                          actions / total         path or navigation
                          navigation actions      classification

  Recovery rate           Recoverable error       Exclude infrastructure
                          events followed by      errors
                          successful continuation 
                          / recoverable error     
                          events                  

  Repeated-action ratio   Repeated actions        Define progress and
                          without progress /      repetition window
                          eligible actions        

  Task efficiency         Report successful       Avoid a misleading
                          completion alongside    single score without
                          action count and        normalization
                          duration                

  Abandonment             Persona outcome is      Do not infer
                          abandoned before        abandonment from an
                          journey success         agent crash

  Hesitation              Measured inactivity or  If timing is
                          repeated inspection     unavailable, report
                          when reliable           unavailable rather than
                          timing/observation data guessing
                          exists                  
  -----------------------------------------------------------------------

Every metric must document numerator, denominator, event inclusion rules
and missing-data behaviour.

## Module M05 --- Journey Library and Configuration

**Purpose:** Define repeatable user journeys and objective success
conditions.

  -------------------------------------------------------------------------
  ID              Feature         Description       Acceptance criteria
  --------------- --------------- ----------------- -----------------------
  JOUR-01         Journey library List built-in and Each journey has a
                                  custom journeys.  stable ID and validated
                                                    schema.

  JOUR-02         Create journey  Define a journey  Invalid journeys cannot
                                  with name, goal,  be saved or executed.
                                  start URL and     
                                  success           
                                  condition.        

  JOUR-03         Journey goal    Describe the user Goal is included in the
                                  outcome in plain  agent's task context.
                                  language.         

  JOUR-04         Entry point     Define the        Runner starts at the
                                  initial page/URL. configured URL after
                                                    URL validation and
                                                    safety checks.

  JOUR-05         Success         Define URL and    Completion is accepted
                  conditions      page-condition    only when all
                                  requirements.     configured success
                                                    conditions hold.

  JOUR-06         Step            Configure         Hard limits are
                  constraints     supported maximum enforced by the runner
                                  steps and         even if the LLM
                                  timeouts.         requests more actions.

  JOUR-07         Journey         Preserve changes  Each run stores the
                  versioning      to journey        exact journey
                                  definitions.      version/configuration
                                                    used.

  JOUR-08         Duplicate       Clone a journey   New journey has a new
                  journey         for modification. identity and does not
                                                    mutate the original.

  JOUR-09         Built-in        Provide           Each template has a
                  journey         registration,     working demo target and
                  templates       purchase and      verified success
                                  form-submission   condition before being
                                  examples where    labelled ready.
                                  supported.        

  JOUR-10         Journey         Enable or disable Disabled journeys
                  activation      a journey for new cannot be selected for
                                  campaigns.        new runs by default;
                                                    history remains
                                                    available.
  -------------------------------------------------------------------------

## Module M06 --- Test Campaign and Execution

**Purpose:** Configure and execute one or more personas against a target
application.

  ------------------------------------------------------------------------------
  ID              Feature          Description            Acceptance criteria
  --------------- ---------------- ---------------------- ----------------------
  EXEC-01         Create campaign  Configure a test       Campaign stores
                                   campaign for a         project, environment,
                                   project/application.   journey, version and
                                                          selected twins.

  EXEC-02         Select journey   Choose a valid journey Backend validates
                                   for the application.   journey compatibility
                                                          before queueing.

  EXEC-03         Select twins     Select at least three  Duplicate/invalid twin
                                   distinct personas for  IDs are rejected; each
                                   the mandatory demo.    execution receives a
                                                          snapshot.

  EXEC-04         Select app       Identify the target    Version is stored with
                  version          version/build.         every run and appears
                                                          in reports.

  EXEC-05         Execution mode   Support existing mock  Mock and LLM modes use
                                   and LLM deciders.      the same run lifecycle
                                                          and event contract.

  EXEC-06         Start run        Queue a campaign run   Authorization is
                                   through the existing   enforced; queued run
                                   API/worker.            is persisted before
                                                          execution begins.

  EXEC-07         Live progress    Expose run and         UI polling/API status
                                   per-persona progress.  reflects persisted
                                                          current state and
                                                          heartbeat.

  EXEC-08         Sequential       Execute personas       No more than
                  execution        sequentially under     configured concurrency
                                   constrained resources. is exceeded; one
                                                          persona's state does
                                                          not leak into another.

  EXEC-09         Step recording   Persist each           A completed or
                                   action/observation as  interrupted run
                                   it occurs.             retains all
                                                          successfully recorded
                                                          prior steps.

  EXEC-10         Screenshot       Capture screenshots    Screenshot references
                  capture          according to existing  resolve through the
                                   capture policy.        authorized API/storage
                                                          path.

  EXEC-11         Outcome          Record completed,      Infrastructure/agent
                  classification   abandoned, blocked or  errors are not
                                   error outcomes using   mislabeled as UX
                                   existing semantics.    friction or user
                                                          abandonment.

  EXEC-12         Run cancellation Safely request         Cancellation stops
                                   cancellation if        future actions,
                                   supported by the       records a terminal
                                   current runner.        status and preserves
                                                          prior evidence.

  EXEC-13         Run history      List previous runs     Results are scoped and
                                   with status and        linked to replay,
                                   summary.               findings and report
                                                          endpoints.

  EXEC-14         Preflight checks Check target           Unavailable target or
                                   availability and       invalid configuration
                                   configuration before   is reported before
                                   consuming LLM budget.  execution where
                                                          feasible.

  EXEC-15         LLM budget       Display selected       Do not promise
                  visibility       provider/mode and      completion if rate
                                   known run constraints. limits or
                                                          configuration prevent
                                                          it; retain existing
                                                          pacing/fallback logic.
  ------------------------------------------------------------------------------

## Module M07 --- Journey Replay and Evidence Viewer

**Purpose:** Let reviewers inspect what each persona saw and did.

  -------------------------------------------------------------------------
  ID              Feature         Description        Acceptance criteria
  --------------- --------------- ------------------ ----------------------
  REPLAY-01       Timeline        Display recorded   Timeline matches
                                  events in          persisted step order
                                  execution order.   and timestamps.

  REPLAY-02       Screenshot per  Display the        Missing screenshots
                  step            screenshot         show an explicit
                                  associated with a  unavailable state; no
                                  step when          screenshot is
                                  available.         fabricated.

  REPLAY-03       Before/after    Display pre-action Images are associated
                  screenshots     and post-action    with the correct step
                                  images when        and clearly labelled.
                                  recorded.          

  REPLAY-04       Action details  Show action type,  Displayed details come
                                  target and result. from recorded events.

  REPLAY-05       Decision        Show the agent's   UI distinguishes
                  explanation     recorded decision  recorded rationale
                                  rationale where    from an explanation
                                  available.         generated later.

  REPLAY-06       URL history     Show URL/page      URL corresponds to the
                                  transitions.       recorded step.

  REPLAY-07       Duration        Show measured      Missing timing is
                                  action or step     shown as unavailable,
                                  duration when      not zero.
                                  available.         

  REPLAY-08       Error           Mark failed        Agent/infrastructure
                  highlighting    actions and error  errors are visually
                                  events.            distinct from
                                                     user-facing friction.

  REPLAY-09       Finding markers Link findings to   Selecting a finding
                                  the relevant step  opens the
                                  and evidence.      corresponding replay
                                                     position.

  REPLAY-10       Persona filter  Filter replay by   Only selected persona
                                  persona execution. events are displayed.

  REPLAY-11       Step navigation Navigate           Navigation changes the
                                  forward/backward   selected stored event
                                  through recorded   without rerunning the
                                  steps.             agent.

  REPLAY-12       Secure          Serve private      Unauthorized users
                  screenshot      screenshots        cannot retrieve
                  delivery        through authorized private screenshot
                                  API access.        objects.
  -------------------------------------------------------------------------

Replay must read persisted events and screenshots. It must not call the
LLM or rerun Playwright.

## Module M08 --- UX Friction and Accessibility Analysis

**Purpose:** Identify explainable usability and accessibility problems.

### 8.1 Usability findings

  ----------------------------------------------------------------------------------
  ID            Feature       Description          Acceptance criteria
  ------------- ------------- -------------------- ---------------------------------
  UX-01         Confusing     Detect labels whose  Finding identifies the element,
                labels        purpose is unclear   evidence and why the label may
                              or inconsistent with confuse the tested persona;
                              observed task        LLM-only speculation is labelled
                              context.             as such.

  UX-02         Dead-end      Detect a journey     Finding references the blocked
                detection     state where no       step and verified page/action
                              viable next action   evidence.
                              or recovery path is  
                              available.           

  UX-03         Excessive     Identify unnecessary Report includes actual
                steps         interactions or      action/step count and comparison
                              repeated navigation  basis; do not call a workflow
                              in a configured      excessive without a defined
                              journey.             baseline or rationale.

  UX-04         Unclear       Detect error         Finding includes the exact
                errors        messages that do not observed message and affected
                              explain the problem  form/control when available.
                              or recovery action.  

  UX-05         Interaction   Detect clicks,       Finding distinguishes application
                failure       fills, submissions   failure from
                              or navigation        Playwright/agent/infrastructure
                              actions that fail.   failure.

  UX-06         Repeated      Detect repeated      Finding references repeated event
                actions       actions without      IDs and explains the rule used.
                              meaningful progress. 

  UX-07         Navigation    Detect unnecessary   Finding is backed by URL/action
                confusion     backtracking or      sequence and is not based solely
                              repeated visits      on a persona's unsupported claim.
                              inconsistent with    
                              the task path.       

  UX-08         Missing       Detect absence of    Check defines the expected
                feedback      expected             feedback condition and evidence
                              confirmation/error   window.
                              feedback after an    
                              action.              

  UX-09         Abandonment   Record when a        Finding/metric links to last
                              persona abandons     observed step and correct persona
                              before success.      outcome; infrastructure errors
                                                   are excluded.

  UX-10         Form friction Identify validation, Finding identifies the
                              label, instruction   field/form, observed behaviour
                              or submission        and reproducible evidence.
                              problems.            
  ----------------------------------------------------------------------------------

### 8.2 Accessibility findings

  ------------------------------------------------------------------------
  ID               Feature          Description        Acceptance criteria
  ---------------- ---------------- ------------------ -------------------
  A11Y-01          Contrast         Measure text/UI    Report actual
                                    contrast where     ratio, relevant
                                    computed styles    threshold/check
                                    and colours are    type, element and
                                    available.         calculation
                                                       evidence;
                                                       unsupported cases
                                                       are marked
                                                       inconclusive.

  A11Y-02          Accessible names Detect interactive Use
                                    controls with      DOM/accessibility
                                    missing accessible information where
                                    names.             available; include
                                                       element selector
                                                       and evidence.

  A11Y-03          Form labels      Detect missing or  Identify input and
                                    improperly         associated label
                                    associated form    state; distinguish
                                    labels.            accessible name
                                                       from visible label.

  A11Y-04          Keyboard         Check whether      Test uses actual
                   reachability     relevant           keyboard
                                    interactive        interactions; do
                                    elements can be    not claim keyboard
                                    reached using      accessibility from
                                    keyboard           DOM inspection
                                    navigation.        alone.

  A11Y-05          Focus visibility Detect missing or  Capture focus state
                                    insufficiently     and supporting
                                    visible focus      style/screenshot
                                    indication.        evidence where
                                                       feasible.

  A11Y-06          Semantic         Inspect heading    Finding references
                   structure        hierarchy and      the actual DOM
                                    semantic controls. structure and
                                                       states the limited
                                                       rule being checked.

  A11Y-07          Image            Detect images      Distinguish
                   alternatives     missing            decorative images
                                    alternative text   from informative
                                    where applicable.  images where
                                                       possible; uncertain
                                                       classification is
                                                       marked for review.

  A11Y-08          Button semantics Detect interactive Evidence includes
                                    elements with      the element
                                    unclear or missing role/name or
                                    accessible         missing state.
                                    names/semantics.   

  A11Y-09          Input            Detect missing     Finding references
                   instructions     instructions or    the relevant
                                    accessible error   control and actual
                                    descriptions in    DOM relationships.
                                    tested forms.      

  A11Y-10          Zoom/reflow      Check layout at    Store viewport/zoom
                                    configured         and screenshot
                                    zoom/viewport      evidence; report
                                    settings.          observed
                                                       overflow/clipping
                                                       rather than
                                                       asserting full WCAG
                                                       conformance.
  ------------------------------------------------------------------------

### 8.3 Finding explanation contract

Each finding should contain, where applicable:

-   Stable finding ID.
-   Category and rule/check ID.
-   Title.
-   Description of what happened.
-   URL and page context.
-   Element selector/role/name.
-   Affected twin/persona.
-   Relevant run, persona-run and step IDs.
-   Screenshot/DOM evidence references.
-   Measured facts.
-   Inference and confidence, if applicable.
-   User impact.
-   Suggested remediation.
-   Severity and rationale.
-   Review status.

Use deterministic checks for measurable facts. Use the LLM for
contextual explanation and remediation suggestions, with evidence passed
into the prompt. The LLM must not invent selectors, screenshots,
measurements or events.

## Module M09 --- Findings Management and Human Review

**Purpose:** Let a UX/QA reviewer validate, reject and track findings.

  -------------------------------------------------------------------------------------
  ID            Feature         Description                Acceptance criteria
  ------------- --------------- -------------------------- ----------------------------
  FIND-01       Findings list   List findings for a        Filters and counts match
                                run/project.               persisted findings.

  FIND-02       Severity        Assign                     Severity is stored and
                                critical/high/medium/low   rationale is visible;
                                severity with rationale.   priority calculation is
                                                           documented.

  FIND-03       Finding detail  Show explanation, impact,  All displayed evidence links
                                evidence and suggested     to the correct source
                                fix.                       records.

  FIND-04       Persona         Show which twins           Persona associations are
                association     encountered the issue.     derived from linked run/step
                                                           evidence.

  FIND-05       Accept finding  Allow reviewer to accept a Review status, reviewer and
                                finding.                   timestamp persist and appear
                                                           in report.

  FIND-06       Reject finding  Allow reviewer to reject a Rejection reason persists;
                                finding with reason.       finding is excluded from
                                                           accepted-finding totals.

  FIND-07       Reset review    Allow authorized reviewer  Status returns to pending
                                to reset a review where    with an audit record; prior
                                supported.                 decision remains auditable.

  FIND-08       Review comments Store reviewer notes.      Notes are linked to the
                                                           finding/review and
                                                           timestamped.

  FIND-09       Review history  Display status changes and History is chronological and
                                reviewer actions.          cannot be silently
                                                           overwritten.

  FIND-10       Duplicate       Group repeated findings    Original evidence links are
                consolidation   across personas/runs where preserved; merging does not
                                evidence indicates the     discard source findings.
                                same issue.                

  FIND-11       Priority score  Rank findings using        Score is
                                documented severity and    deterministic/reproducible
                                impact factors.            for the same inputs and its
                                                           components are explainable.

  FIND-12       Resolution      Mark an accepted issue as  Resolved status is distinct
                tracking        resolved when a            from verified status.
                                reviewer/developer records 
                                a fix.                     

  FIND-13       Fix             Verify a resolved finding  Finding is marked verified
                verification    against a subsequent       only when a configured check
                                run/version.               or reviewer confirms the
                                                           fix.
  -------------------------------------------------------------------------------------

### 9.1 Finding lifecycle

Suggested lifecycle:

`Detected → Pending Review → Accepted / Rejected → Resolved → Verified`

The implementation must respect the existing review model and avoid
introducing incompatible statuses without migration and API review.

## Module M10 --- Analytics and Comparison

**Purpose:** Summarize run outcomes and compare
sessions/personas/application versions.

  ---------------------------------------------------------------------------------
  ID             Feature         Description                Acceptance criteria
  -------------- --------------- -------------------------- -----------------------
  AN-01          Journey         Show completed personas    Numerator/denominator
                 completion      versus eligible persona    and excluded statuses
                                 runs.                      are documented.

  AN-02          Abandonment     Show abandoned outcomes    Counts use the existing
                                 separately from            outcome definitions.
                                 blocked/error outcomes.    

  AN-03          Persona         Compare outcomes and       Same metric definitions
                 comparison      measured behaviour across  and compatible journeys
                                 selected twins.            are used; missing data
                                                            is visible.

  AN-04          Retry analytics Compare retry metrics      Metric is derived from
                                 across runs.               stored events and
                                                            definition is shown.

  AN-05          Recovery        Compare recovery rates.    Only recoverable errors
                 analytics                                  are included in the
                                                            denominator.

  AN-06          Finding         Show findings by           Totals reconcile with
                 distribution    severity/category/review   the findings API.
                                 state.                     

  AN-07          Accessibility   Summarize detected         Report distinguishes
                 summary         accessibility              passed, failed,
                                 checks/findings.           inconclusive and
                                                            not-run checks where
                                                            supported.

  AN-08          Behaviour       Show measured behaviour    Each point links to a
                 trends          over multiple sessions.    source run and uses
                                                            compatible definitions.

  AN-09          Application     Compare two versions of    UI identifies
                 version         the same application using mismatched test
                 comparison      equivalent journeys and    conditions; comparison
                                 twins.                     warns when runs are not
                                                            directly comparable.

  AN-10          Historical      Show changes over time.    Data is filtered by
                 analytics                                  project/application and
                                                            authorized scope.
  ---------------------------------------------------------------------------------

### 10.1 Before/after comparison

The comparison should include: - Application version identifiers. -
Journey and success-condition versions. - Twin IDs and profile
versions. - Completion/abandonment/blocked/error outcomes. - Action
counts and durations where available. - Retry and recovery metrics. -
Findings introduced, repeated, resolved and verified. - Persona-specific
differences.

Do not claim a causal improvement in real-world conversion or user
satisfaction from synthetic testing alone.

### 10.2 Journey abandonment heatmap

  -----------------------------------------------------------------------
  ID                Feature           Description       Acceptance
                                                        criteria
  ----------------- ----------------- ----------------- -----------------
  HEAT-01           Step-level        Aggregate         Counts are
                    abandonment       abandoned runs by derived from
                                      last observed     actual persona
                                      journey           outcomes and last
                                      step/page.        recorded steps.

  HEAT-02           Visual heatmap    Display relative  Legend and
                                      abandonment       denominator are
                                      concentration by  visible;
                                      step/page.        empty/missing
                                                        data is not
                                                        represented as
                                                        zero.

  HEAT-03           Persona filter    Filter heatmap by Results reconcile
                                      twin/persona.     with filtered run
                                                        records.

  HEAT-04           Drill-down        Open runs that    Each contributing
                                      contributed to a  run is accessible
                                      heatmap cell.     only to
                                                        authorized users.
  -----------------------------------------------------------------------

This is a synthetic test-result heatmap, not a real-user traffic
heatmap.

## Module M11 --- Reports and Exports

**Purpose:** Produce actionable QA deliverables.

  -----------------------------------------------------------------------------
  ID              Feature         Description       Acceptance criteria
  --------------- --------------- ----------------- ---------------------------
  REPORT-01       Run summary     Summarize         Report values match
                                  campaign, journey persisted run records.
                                  and persona       
                                  outcomes.         

  REPORT-02       Persona summary Summarize each    Each summary links to its
                                  twin's outcome    persona-run and evidence.
                                  and observed      
                                  friction.         

  REPORT-03       Journey summary Show completion,  Statuses are not conflated.
                                  abandonment,      
                                  blocked and error 
                                  outcomes.         

  REPORT-04       Prioritized     List findings     Severity, score/rationale
                  findings        ordered by        and review state are
                                  documented        included.
                                  priority.         

  REPORT-05       Evidence report Include           Links resolve through
                                  screenshots, step authorized access; missing
                                  references and    evidence is identified.
                                  relevant DOM      
                                  evidence.         

  REPORT-06       Remediation     Include proposed  Suggestions are tied to a
                  suggestions     fixes.            finding and do not claim
                                                    implementation has
                                                    occurred.

  REPORT-07       Accessibility   Summarize         Report clearly states which
                  section         accessibility     checks were run and does
                                  checks and        not claim full conformance.
                                  limitations.      

  REPORT-08       Review summary  Show accepted,    Counts match review
                                  rejected and      records.
                                  pending findings. 

  REPORT-09       Markdown export Export a readable Export includes run
                                  Markdown report.  metadata, findings and
                                                    evidence references.

  REPORT-10       PDF export      Generate a        PDF content matches the
                                  downloadable PDF  report API and handles long
                                  report if         reports.
                                  supported by the  
                                  chosen            
                                  implementation.   

  REPORT-11       CSV export      Export findings   CSV columns are stable,
                                  in a structured   escaped and match
                                  CSV.              authorized findings.

  REPORT-12       Jira export     Create Jira       Requires explicit
                                  issues from       connection/authorization;
                                  selected accepted maps summary, description,
                                  findings.         severity and evidence
                                                    links; reports per-ticket
                                                    success/failure.

  REPORT-13       Export audit    Record export     Export actions are
                                  operation         traceable without logging
                                  metadata where    secrets.
                                  appropriate.      
  -----------------------------------------------------------------------------

Jira integration is optional for the hackathon. Do not block core report
generation on Jira credentials.

## Module M12 --- Settings, Security and Integrations

**Purpose:** Configure the application safely and expose system health.

  -----------------------------------------------------------------------------------
  ID             Feature          Description            Acceptance criteria
  -------------- ---------------- ---------------------- ----------------------------
  SET-01         User profile     Manage basic user      Changes persist and are
                                  display information.   scoped to the authenticated
                                                         user.

  SET-02         Workspace        Manage workspace       Only authorized roles can
                 settings         metadata where         modify settings.
                                  workspace support      
                                  exists.                

  SET-03         LLM status       Display configured     No API keys or secrets are
                                  provider               returned to the browser.
                                  availability/status    
                                  from backend health    
                                  information.           

  SET-04         Backend status   Display                Status reflects actual
                                  backend/store/worker   health endpoints and
                                  health.                distinguishes degraded
                                                         services.

  SET-05         Execution        Expose supported run   Server-side hard limits
                 settings         limits/timeouts.       remain authoritative.

  SET-06         Browser settings Display supported      UI only offers settings
                                  browser configuration. implemented by the runner.

  SET-07         Storage status   Display local/Supabase No connection strings or
                                  storage mode where     secrets are exposed.
                                  safe.                  

  SET-08         Run-token        Secure run/review      Protected endpoints reject
                 authorization    operations using       missing/invalid tokens when
                                  existing token         configured.
                                  conventions.           

  SET-09         Integration      Manage optional Jira   Credentials are stored
                 settings         integration            securely server-side and
                                  configuration.         never returned in full.

  SET-10         Activity/audit   Record significant     Events contain
                 events           project, run and       actor/action/time/resource
                                  review actions.        and avoid secrets or
                                                         sensitive payloads.
  -----------------------------------------------------------------------------------

------------------------------------------------------------------------

# 4. API capability requirements

The following is a logical API inventory. Before implementation, inspect
existing routes and preserve current contracts. Do not duplicate
existing endpoints unnecessarily.

## 4.1 Existing API capabilities to preserve

-   `GET /healthz`
-   `GET /api/status`
-   `GET /api/personas`
-   `GET /api/journeys`
-   `POST /api/runs`
-   `GET /api/runs`
-   `GET /api/runs/{id}`
-   `GET /api/runs/{id}/replay`
-   `GET /api/runs/{id}/findings`
-   `PATCH /api/runs/{id}/findings/{fid}/review`
-   `GET /api/runs/{id}/report`
-   `GET /api/runs/{id}/metrics`

## 4.2 Proposed twin API capabilities

Implement only after mapping them to existing routing conventions:

  ------------------------------------------------------------------------------------------
  Method          Logical path                                               Purpose
  --------------- ---------------------------------------------------------- ---------------
  GET             `/api/twins`                                               List twins

  POST            `/api/twins`                                               Create twin

  GET             `/api/twins/{id}`                                          Retrieve twin

  PATCH           `/api/twins/{id}`                                          Create a new
                                                                             profile version
                                                                             from edited
                                                                             traits

  GET             `/api/twins/{id}/versions`                                 List versions

  GET             `/api/twins/{id}/history`                                  List
                                                                             observations

  GET             `/api/twins/{id}/metrics`                                  Retrieve
                                                                             behavioural
                                                                             metrics

  POST            `/api/twins/{id}/observations/{observation_id}/validate`   Accept/reject
                                                                             observation or
                                                                             apply an
                                                                             existing review
                                                                             workflow to it
  ------------------------------------------------------------------------------------------

The exact request/response schemas must be documented in OpenAPI and
tested.

## 4.3 Run API integration

Extend `POST /api/runs` only as needed to select reusable twins.

Requirements: - Existing requests remain valid. - Twin IDs are
validated. - The exact twin version is snapshotted at run creation. -
Persona-run records retain the snapshot. - Queue semantics remain
unchanged. - Unauthorized or cross-workspace IDs are rejected. - A run
can proceed using the original persona path if optional twin context is
absent.

------------------------------------------------------------------------

# 5. Data model requirements

Inspect the actual schema before writing migrations. Reuse existing
`runs`, `persona_runs`, `steps`, `reports`, `reviews` and storage
structures where appropriate.

Suggested new logical tables:

## 5.1 `digital_twins`

Stores persistent twin identity and current profile pointer.

Suggested fields: - `id` - `workspace_id` where applicable - `name` -
`description` - `source` - `current_version` - `traits` - `is_active` -
`created_at` - `updated_at`

## 5.2 `twin_versions`

Stores immutable snapshots.

Suggested fields: - `id` - `twin_id` - `version` - `traits_snapshot` -
`change_reason` - `created_by` - `created_at`

Constraint: unique `(twin_id, version)`.

## 5.3 `behaviour_observations`

Stores raw-linked observations and inferred patterns.

Suggested fields: - `id` - `twin_id` - `run_id` - `persona_run_id` -
`observation_type` - `evidence` - `inferred_pattern` - `confidence` -
`validation_status` - `review_reason` - `created_at` - `reviewed_at` -
`reviewed_by`

## 5.4 `twin_metrics`

Stores deterministic per-run metrics.

Suggested fields: - `id` - `twin_id` - `run_id` - `persona_run_id` -
`metrics` - `created_at`

## 5.5 Relationships and integrity

-   Twin versions reference a twin.
-   Observations reference a twin and source run/persona-run.
-   Metrics reference a twin and source run/persona-run.
-   Run snapshots preserve the exact twin version used.
-   Deleting/archiving a twin must not cascade-delete historical run
    evidence.
-   Use foreign keys and indexes based on actual query patterns.
-   Use transactions for review/version updates.
-   Use RLS/workspace scoping consistent with the deployed Supabase
    security model.
-   Preserve local-store compatibility through the Store abstraction.

Do not add these tables if equivalent structures already exist. Map the
logical requirements to existing structures and document the mapping.

------------------------------------------------------------------------

# 6. Non-functional requirements

  -----------------------------------------------------------------------
  ID               Area             Requirement        Acceptance
                                                       criteria
  ---------------- ---------------- ------------------ ------------------
  NFR-01           Reliability      Existing runs must Existing
                                    remain functional. regression tests
                                                       pass.

  NFR-02           LLM gateway      All model calls    No direct provider
                                    use existing       calls are added
                                    gateway.           outside `app/llm`.

  NFR-03           Persistence      All new data uses  Local and Supabase
                                    Store abstraction. implementations
                                                       satisfy the same
                                                       contract.

  NFR-04           Resource usage   Support            Measure memory and
                                    constrained Render run time; keep
                                    free-plan          configured
                                    resources.         concurrency
                                                       limits.

  NFR-05           Rate limiting    Respect provider   Additional context
                                    pacing/fallback.   does not bypass
                                                       limiter or
                                                       fallback logic.

  NFR-06           Security         Protect run/review Authorization
                                    operations and     tests pass;
                                    private evidence.  secrets are not
                                                       exposed.

  NFR-07           Data integrity   Preserve snapshots Tests prove
                                    and review         historical records
                                    history.           remain unchanged.

  NFR-08           Observability    Record errors and  Logs are
                                    lifecycle changes. actionable and do
                                                       not contain
                                                       credentials.

  NFR-09           Accessibility    Frontend controls  Basic keyboard and
                                    are keyboard       accessible-name
                                    accessible and     checks pass.
                                    labelled.          

  NFR-10           API stability    Preserve existing  Existing
                                    consumers.         request/response
                                                       tests pass or
                                                       versioned changes
                                                       are documented.

  NFR-11           Performance      Avoid excessive    Measure query
                                    DB/LLM work.       count, context
                                                       size, token use
                                                       and run duration.

  NFR-12           Truthfulness     Do not             UI and reports
                                    misrepresent       label synthetic
                                    simulated data.    outcomes and
                                                       inferred metrics
                                                       appropriately.
  -----------------------------------------------------------------------

------------------------------------------------------------------------

# 7. Frontend information architecture

Recommended navigation:

``` text
PersonaPilot
|
+-- Workspace
|   +-- Dashboard
|   +-- Projects
|   +-- Applications
|   +-- Journeys
|   +-- Campaigns
|
+-- Intelligence
|   +-- Digital Twin Library
|   +-- Twin Details
|   +-- Behavioural Intelligence
|   +-- Twin Memory & History
|   +-- Twin Versions
|
+-- Testing
|   +-- Test Execution
|   +-- Live Run Progress
|   +-- Journey Replay
|   +-- UX & Accessibility
|   +-- Findings & Reviews
|
+-- Analytics
|   +-- Campaign Analytics
|   +-- Persona Comparison
|   +-- Version Comparison
|   +-- Abandonment Heatmap
|
+-- Deliverables
|   +-- Reports
|   +-- Exports
|
+-- Settings
    +-- Profile
    +-- Workspace
    +-- LLM Status
    +-- Integrations
```

### Frontend acceptance criteria

-   Every visible control performs a real action or is explicitly
    disabled with an explanation.
-   Loading, empty, success and error states exist for each data-driven
    screen.
-   API data is not replaced with hardcoded demonstration values.
-   Run progress uses the existing API polling model unless a better
    supported mechanism is already implemented.
-   Screenshots use authorized backend URLs.
-   Review actions update the backend and refresh displayed state.
-   Forms validate inputs and display backend validation errors.
-   Responsive layout supports the intended demo display size.
-   Accessibility basics are applied to the frontend itself.

------------------------------------------------------------------------

# 8. Demo application requirements

The demo application should be a controlled e-commerce site with
intentionally planted issues.

Suggested versions:

-   V1: flawed experience.
-   V2: corrected experience.

Suggested planted issues:

  ----------------------------------------------------------------------------------------
  ID          Issue          V1 behaviour   V2 correction             Verification
  ----------- -------------- -------------- ------------------------- --------------------
  DEMO-01     Unclear CTA    Ambiguous      Descriptive label         Check
                             action label                             accessible/visible
                                                                      name

  DEMO-02     Poor form      Generic error  Specific corrective       Trigger invalid
              feedback       message        instruction               input

  DEMO-03     Low contrast   Insufficient   Improved contrast         Deterministic
                             contrast on a                            contrast calculation
                             control                                  

  DEMO-04     Excessive      Unnecessary    Simplified workflow       Compare equivalent
              steps          checkout step                            journey step counts

  DEMO-05     Missing        Interactive    Add accessible name       DOM/accessibility
              accessible     control lacks                            check
              name           a name                                   

  DEMO-06     Weak keyboard  Relevant       Correct                   Real keyboard
              support        control cannot focus/order/interaction   navigation test
                             be                                       
                             reached/used                             

  DEMO-07     Missing        No clear       Visible confirmation      Verify expected
              confirmation   feedback after                           state after action
                             action                                   
  ----------------------------------------------------------------------------------------

Acceptance criteria: - The same journey works sufficiently in V1 for the
agent to explore and reveal planted issues. - V1 issues are detectable
by implemented checks or reproducible agent events. - V2 fixes are real
code changes, not report-only changes. - The same twins and equivalent
journey are used in comparison. - The system reports remaining/new
issues as well as resolved issues.

------------------------------------------------------------------------

# 9. Hackathon delivery scope

## 9.1 P0 --- Mandatory demo

Must be complete and reliable:

-   Three personas execute one journey.
-   Real LLM mode works through the existing gateway.
-   Step-by-step replay with screenshots works.
-   Usability friction is detected and explained.
-   Accessibility checks cover contrast, accessible names/labels and
    keyboard navigation to the extent implemented.
-   Findings are prioritized with suggested fixes.
-   Human reviewer can accept/reject findings.
-   Run/report data persists in the configured storage mode.

## 9.2 P1 --- Primary differentiation

Implement after P0 is stable:

-   Reusable digital twin identities.
-   Immutable twin versions.
-   Run-level twin snapshots.
-   Raw behavioural observations.
-   Deterministic behavioural metrics.
-   Reviewer validation of observations.
-   Accepted history supplied to subsequent LLM decisions.
-   A second run demonstrating reuse of the same twins.

## 9.3 P2 --- Bonus and post-demo

-   Before/after app version comparison.
-   Abandonment heatmap.
-   Jira export.
-   Persona generator.
-   Advanced analytics.
-   Multi-workspace management beyond the minimal agency workflow.

Do not let P2 work jeopardize P0 reliability.

------------------------------------------------------------------------

# 10. Implementation sequence and exit criteria

## Phase 0 --- Repository audit

Tasks: 1. Read project instructions, `docs/ARCHITECTURE.md` and
`decision.md`. 2. Inspect actual backend, frontend, schema and tests. 3.
Map every feature ID to existing implementation. 4. Identify
documentation/code mismatches. 5. Identify migration and compatibility
risks.

Deliverables: - `docs/FEATURE_IMPLEMENTATION_MATRIX.md` - Updated
architecture proposal. - List of blockers and decisions.

Exit criteria: - Every feature is marked EXISTS, PARTIAL, MISSING,
BLOCKED or DEFERRED with evidence. - No implementation assumptions
remain undocumented.

## Phase 1 --- Stabilize mandatory backend

Tasks: 1. Run current tests. 2. Run a three-persona real-LLM journey. 3.
Verify screenshots and replay. 4. Verify findings and reviews. 5. Verify
local persistence. 6. Test Supabase against a real project if
credentials/environment are available. 7. Measure deployment/resource
behaviour.

Exit criteria: - Mandatory journey is reproducible. - Existing tests
pass. - Infrastructure errors are not reported as UX findings.

## Phase 2 --- Digital twin foundation

Tasks: 1. Design twin schemas based on existing persona models. 2. Add
versioned twin persistence. 3. Add Store methods and local/Supabase
implementations. 4. Add twin API endpoints. 5. Convert existing presets
into reusable twins. 6. Snapshot twin version into each persona run.

Exit criteria: - A twin can be created, retrieved, versioned and
reused. - A later profile update does not alter an earlier run
snapshot. - Local and Supabase Store contracts are aligned.

## Phase 3 --- Behaviour observation and metrics

Tasks: 1. Map existing step events to observable behaviour. 2. Implement
deterministic observation extraction. 3. Implement metric definitions.
4. Persist observations and per-run metrics. 5. Add tests for edge cases
and missing data.

Exit criteria: - Observations are traceable to recorded steps. - Metrics
are reproducible. - Agent errors are not classified as UX friction.

## Phase 4 --- Behaviour memory and context-aware decisions

Tasks: 1. Implement observation review/validation. 2. Implement bounded
accepted-history retrieval. 3. Build behavioural context from snapshot
and accepted observations. 4. Integrate context into the existing LLM
decision path. 5. Add graceful fallback if memory is unavailable. 6.
Test accepted, pending and rejected observations separately.

Exit criteria: - Accepted history reaches the next run's decision
context. - Pending/rejected observations do not become established
facts. - Existing mock/LLM runs still work.

## Phase 5 --- Findings and comparison

Tasks: 1. Verify deterministic accessibility checks. 2. Improve evidence
association and finding consolidation. 3. Implement reviewer workflow.
4. Implement version comparison. 5. Add report updates.

Exit criteria: - Every finding has traceable evidence. - Reviewer
actions persist. - Comparison identifies test-condition mismatches.

## Phase 6 --- API freeze and frontend

Tasks: 1. Publish final OpenAPI contract. 2. Complete backend
integration/regression tests. 3. Build dashboard and project screens. 4.
Build twin library and twin details. 5. Build campaign and live
execution screens. 6. Build replay and finding review. 7. Build
analytics, reports and comparison.

Exit criteria: - Frontend uses real APIs. - No critical workflow uses
placeholder controls. - A user can complete the end-to-end demo without
developer intervention.

## Phase 7 --- Final demo validation

Run the complete scenario: 1. Create/select one demo project. 2.
Register V1 application. 3. Select three reusable twins. 4. Execute the
same purchase journey. 5. Inspect screenshots and replay. 6. Review
findings and observations. 7. Accept selected findings/observations. 8.
Correct planted V1 issues and deploy/register V2. 9. Re-run using the
same twin identities and equivalent journey. 10. Compare outcomes and
explain limitations.

Exit criteria: - All mandatory hackathon acceptance criteria pass. - The
behavioural memory loop is visible and evidence-backed. - Demo can be
run from documented instructions.

------------------------------------------------------------------------

# 11. Test requirements

For every implemented feature, add appropriate tests.

### Unit tests

-   Profile validation.
-   Twin version creation and immutability.
-   Observation extraction.
-   Metric calculations.
-   Context building and truncation.
-   Confidence validation.
-   Review state transitions.
-   Finding priority calculation.

### Store contract tests

Run the same logical tests against: - Local Store. - Supabase Store,
using a real project or controlled integration environment when
available.

### API tests

-   Authentication.
-   Request validation.
-   Response schemas.
-   Not-found handling.
-   Unauthorized/cross-workspace access.
-   Backward compatibility.

### Integration tests

-   Create twin → start run → snapshot version.
-   Execute run → persist steps/screenshots.
-   Extract observations → persist metrics.
-   Accept observation → retrieve in second run.
-   Reject observation → exclude from context.
-   Update twin → previous snapshot remains unchanged.

### Regression tests

Verify existing: - Mock runs. - LLM runs. - Persona presets. - CLI
runner. - Queue worker. - Screenshot storage. - Replay. - Findings. -
Reviews. - Markdown report. - Local persistence. - Supabase persistence.

### Performance checks

Measure: - Browser memory. - API memory. - Run duration. - Database
query count. - LLM request count. - Prompt/context token size. -
Screenshot storage volume.

------------------------------------------------------------------------

# 12. Required documentation updates

Maintain these files:

  -------------------------------------------------------------------------
  File                                      Responsibility
  ----------------------------------------- -------------------------------
  `docs/ARCHITECTURE.md`                    Current implemented
                                            architecture and component
                                            boundaries

  `docs/BEHAVIOURAL_INTELLIGENCE.md`        Detailed twin, memory,
                                            observation and evolution
                                            design

  `docs/FEATURE_IMPLEMENTATION_MATRIX.md`   Feature IDs, status, files,
                                            tests and acceptance

  `decision.md`                             Architectural decisions and
                                            rationale

  `README.md`                               Setup, execution, environment
                                            and demo instructions
  -------------------------------------------------------------------------

Documentation must distinguish implemented, tested, deployed and planned
functionality.

------------------------------------------------------------------------

# 13. Definition of done

A feature is complete only when:

1.  Its acceptance criteria are met.
2.  Backend behaviour is implemented where required.
3.  Persistence uses the Store abstraction where required.
4.  Frontend interaction is connected where required.
5.  Validation and error handling exist.
6.  Relevant tests pass.
7.  Security and authorization are verified where relevant.
8.  Documentation is updated.
9.  No existing mandatory workflow is broken.
10. Implementation status is recorded accurately.

A feature is not complete merely because: - A component exists. - A
route returns hardcoded data. - A button is visible. - A schema has been
written but not exercised. - A test is skipped. - A deployment file
exists but has not been deployed.

------------------------------------------------------------------------

# 14. Instructions to the coding agent

You are implementing this specification in an existing repository.

**Do not immediately generate or rewrite the entire application.**

First: 1. Inspect the repository. 2. Read the existing architecture and
decision log. 3. Create the feature implementation matrix. 4. Map
existing code to the feature IDs in this document. 5. Identify the
smallest safe implementation sequence. 6. Document architecture
decisions and risks.

Then begin implementation in the defined phases.

For each phase: - State the intended scope. - List files to
create/modify. - Implement a small coherent change. - Add tests. - Run
relevant tests. - Fix regressions. - Update documentation and status. -
Report what is actually complete.

Do not ask for approval for routine implementation details that can be
resolved by repository inspection. Ask only when a genuinely blocking
product or security decision cannot be inferred.

Do not replace working components without evidence that replacement is
necessary.

Do not silently change API contracts, database semantics or existing run
lifecycle.

**Final objective:** Deliver a reliable AI-powered UX testing
application for QA agencies, with persistent behavioural digital twins
as its primary differentiation, while satisfying all mandatory hackathon
requirements.

------------------------------------------------------------------------

# 15. Additional required capabilities --- Human Tester Memory, Network Intelligence and Cross-Persona Synthesis

These capabilities extend the existing feature catalogue. They must
integrate with the current Store, run, persona, step, finding and review
architecture. They must not replace the existing modules.

## Module M13 --- Human Tester Knowledge Base and Continuity Memory

**Purpose:** Preserve the work of human QA/UX testers across days and
testing sessions. The AI agent must be able to retrieve previous notes,
reviews, known bugs, rejected findings, attempted fixes and unresolved
work before starting a new test. This reduces repeated investigation,
repeated false positives and unnecessary LLM calls.

This is a knowledge and workflow memory, not simply a chat-history
store.

### 15.1 Features

  ----------------------------------------------------------------------------------------
  ID                Feature            Description                    Acceptance criteria
  ----------------- ------------------ ------------------------------ --------------------
  HUMAN-01          Human tester notes Allow a tester to add a note   Note is persisted
                                       to a project, application,     with author,
                                       journey, run, step or finding. timestamp, scope and
                                                                      linked entity; it
                                                                      remains available in
                                                                      later sessions.

  HUMAN-02          Review history     Preserve human accept/reject   A later session can
                                       decisions, comments,           retrieve the
                                       corrections and review         original decision
                                       timestamps.                    and rationale; prior
                                                                      review records are
                                                                      not overwritten.

  HUMAN-03          Known issue        Maintain known issues with     An issue can be
                    register           description, evidence,         marked open, in
                                       affected application/version,  progress, fixed,
                                       status and owner where         verified or
                                       available.                     wont-fix; status
                                                                      changes are audited.

  HUMAN-04          Carry-forward work Show unresolved findings and   Open items appear in
                    queue              tester notes when the project  the next session's
                                       is reopened on a later day.    project context and
                                                                      can be filtered by
                                                                      status, severity and
                                                                      owner.

  HUMAN-05          Previous-session   Produce a compact summary of   Summary is generated
                    summary            what was tested, what was      from persisted
                                       found, what was reviewed, what records and links
                                       was fixed and what remains.    back to source runs,
                                                                      notes and findings.

  HUMAN-06          Agent pre-test     Before a new run, retrieve     The agent receives a
                    briefing           relevant known issues,         bounded,
                                       previous findings, rejected    source-linked
                                       findings, accepted fixes and   briefing before
                                       tester notes.                  making decisions;
                                                                      missing memory does
                                                                      not prevent a run.

  HUMAN-07          Duplicate          Compare newly detected issues  Agent can identify a
                    rediscovery        with                           likely existing
                    prevention         known/open/rejected/verified   issue and link new
                                       issues.                        evidence to it
                                                                      rather than creating
                                                                      an unnecessary
                                                                      duplicate; uncertain
                                                                      matches remain
                                                                      reviewable.

  HUMAN-08          Rejected finding   Retain why a reviewer rejected The agent is warned
                    memory             a finding, including the       about the previous
                                       scope/version where that       rejection and its
                                       rejection applies.             reason; it does not
                                                                      blindly suppress a
                                                                      potentially valid
                                                                      issue in a changed
                                                                      version.

  HUMAN-09          Fix verification   Preserve the proposed fix,     A finding is not
                    memory             implementation note and later  considered fixed
                                       verification evidence.         solely because a
                                                                      note says so; a
                                                                      later run or
                                                                      explicit reviewer
                                                                      verification is
                                                                      required.

  HUMAN-10          Session handoff    Allow one tester to leave      The next authorized
                                       structured handoff notes for   user can view the
                                       another tester or the AI       handoff, author and
                                       agent.                         creation time.

  HUMAN-11          Searchable project Search notes, findings,        Search results link
                    knowledge          reviews and issue history by   to source records
                                       text, category, version and    and respect
                                       status.                        project/workspace
                                                                      access controls.

  HUMAN-12          Knowledge          Show whether a memory item     Every item displays
                    provenance         came from a human note,        source type,
                                       observed browser event, AI     author/system actor,
                                       inference or reviewer          timestamp and source
                                       decision.                      references.

  HUMAN-13          Memory scope       Scope knowledge to workspace,  A note for one
                                       project, application,          client/application
                                       environment, version, journey  is never injected
                                       or finding as appropriate.     into an unrelated
                                                                      project's agent
                                                                      context.

  HUMAN-14          Memory correction  Allow authorized users to      Corrections preserve
                    and archival       correct, supersede or archive  the prior value and
                                       stale knowledge without        record who changed
                                       erasing audit history.         it and why.

  HUMAN-15          Context budget     Select only relevant memory    Context is ranked,
                    management         for a given journey/run rather bounded and
                                       than sending the entire        source-linked; token
                                       history to the LLM.            usage is measured
                                                                      and does not grow
                                                                      unbounded over time.
  ----------------------------------------------------------------------------------------

### 15.2 Human knowledge item structure

Use a structured record rather than relying on free-form chat alone.

Suggested fields:

-   `id`
-   `workspace_id` where applicable
-   `project_id`
-   `application_id` where applicable
-   `environment_id` where applicable
-   `application_version` where applicable
-   `journey_id` where applicable
-   `run_id` / `persona_run_id` / `step_id` / `finding_id` where
    applicable
-   `item_type`: `tester_note`, `review_decision`, `known_issue`,
    `fix_note`, `handoff`, `verification`
-   `title`
-   `content`
-   `status`
-   `source_type`: `human`, `browser_observation`,
    `deterministic_check`, `llm_inference`, `reviewer_decision`
-   `author_id` or system actor
-   `created_at`
-   `updated_at`
-   `supersedes_id` where applicable

The exact schema must follow the repository's conventions. Do not create
one table per note type if a well-designed shared knowledge-item model
is sufficient. Preserve typed relationships and audit history.

### 15.3 Agent behaviour when using human memory

Before a new test: 1. Resolve the project, application, environment,
journey and target version. 2. Retrieve open issues and relevant prior
findings for that scope. 3. Retrieve reviewer decisions, including
rejected findings and reasons. 4. Retrieve tester notes and handoff
items. 5. Retrieve known fixes and their verification state. 6. Build a
compact, source-linked context. 7. Give the agent instructions to use
this context as prior evidence, not unquestionable truth. 8. Continue to
inspect the current application; do not assume a previously reported
issue still exists.

When a possible issue is detected: 1. Compare it with known issues and
prior findings. 2. If it is likely the same issue, attach new run/step
evidence to the existing issue or create a duplicate candidate for
review. 3. If the application version changed, re-evaluate the issue
rather than automatically suppressing it. 4. If a prior finding was
rejected, consider the rejection reason and scope. 5. Do not suppress a
new issue solely because a similar note exists.

### 15.4 Acceptance scenario

-   Day 1: A human tester records that the checkout confirmation appears
    late after submitting an order and adds a note with the affected
    version and reproduction steps.
-   Day 1: The AI run detects related repeated submission behaviour and
    links its evidence to the known issue or proposes a duplicate match.
-   A reviewer records the issue as accepted/open.
-   Day 2: The same project is opened and a new campaign is started.
-   Before testing, PersonaPilot retrieves the tester note, review
    decision and previous evidence.
-   The agent knows the issue has already been reported and investigates
    whether it still occurs, rather than creating an identical unlinked
    finding.
-   If the issue remains, it adds new evidence to the existing issue; if
    fixed, it records verification evidence; if the application changed,
    it reassesses the issue.

**Acceptance criterion:** The Day 2 run must demonstrate retrieval of
Day 1 human knowledge and correct issue continuity. It must not blindly
skip the relevant test.

------------------------------------------------------------------------

## Module M14 --- Network, Click-Sequence and Invisible Failure Intelligence

**Purpose:** Detect failures that are not obvious from the visual
interface. Track a user interaction from the first click through
subsequent repeated clicks, outgoing requests, server responses, UI
feedback and resulting state changes.

A key target scenario is a slow submit action: the first click sends a
request and the backend stores the record, but the UI gives delayed or
unclear feedback. The user clicks submit five times, causing multiple
requests and potentially multiple database records. A screenshot-only or
DOM-only test may miss this problem.

### 15.5 Features

  ----------------------------------------------------------------------------------
  ID                Feature            Description          Acceptance criteria
  ----------------- ------------------ -------------------- ------------------------
  NET-01            Browser network    Capture relevant     Events are timestamped
                    event capture      Playwright request,  and linked to the active
                                       response and         run/persona/step where
                                       request-failure      correlation is possible.
                                       events during a run. 

  NET-02            Click event        Record click start,  Each click has a stable
                    timeline           target element,      event ID, timestamp,
                                       click result and     selector/role/name where
                                       subsequent UI state. available and
                                                            screenshot/step
                                                            reference where
                                                            available.

  NET-03            Click-to-request   Correlate a click    Correlation records
                    correlation        with requests        confidence and timing;
                                       initiated shortly    ambiguous requests are
                                       after it.            not falsely attributed.

  NET-04            Request-response   Record request       Request and response
                    lifecycle          start, response      events can be inspected
                                       status, duration,    in chronological order;
                                       failure and relevant missing responses are
                                       metadata.            shown as
                                                            pending/failed/unknown
                                                            according to evidence.

  NET-05            Repeated-submit    Detect multiple      A finding can show the
                    detection          submit clicks or     first click through
                                       repeated equivalent  subsequent clicks,
                                       requests for one     correlated request IDs,
                                       logical action.      response statuses and
                                                            timing.

  NET-06            Duplicate          Detect repeated      Report is labelled as
                    side-effect        requests that may    suspected duplicate side
                    suspicion          have caused          effect unless
                                       duplicate            server/database evidence
                                       server-side writes.  confirms duplication;
                                                            browser network evidence
                                                            alone must not claim a
                                                            DB write occurred.

  NET-07            Delayed UI         Measure time between Report includes measured
                    feedback           click, request       timestamps/durations and
                                       response and visible the configured/observed
                                       confirmation/error   feedback condition.
                                       state.               

  NET-08            Missing UI         Detect successful or Finding links the
                    feedback           failed network       request lifecycle to the
                                       activity without     observed UI state and
                                       clear user-visible   clearly states the
                                       confirmation where a expected condition.
                                       confirmation is      
                                       expected.            

  NET-09            Request failure    Detect failed        Distinguish network
                    detection          requests, HTTP error transport failures, HTTP
                                       responses and        failures and
                                       timeouts.            application-level
                                                            errors; preserve status
                                                            and safe diagnostic
                                                            details.

  NET-10            Console and page   Capture relevant     Errors are timestamped
                    errors             browser console      and linked to the
                                       errors and uncaught  run/page; unrelated
                                       page errors.         noise can be filtered
                                                            without deleting raw
                                                            evidence.

  NET-11            UI/network         Identify cases where Finding includes the
                    inconsistency      the server response  exact response evidence
                                       indicates success    and UI state
                                       but the UI continues observation; do not
                                       to show              infer database
                                       loading/error/no     persistence from HTTP
                                       confirmation, or     status alone.
                                       vice versa.          

  NET-12            Loading-state      Observe whether a    Report whether the
                    analysis           control indicates    control remained
                                       that submission is   enabled, showed
                                       in progress and      loading/disabled state,
                                       prevents accidental  and how long feedback
                                       repeated submission. took.

  NET-13            Request sequence   Reconstruct the      Reviewer can inspect the
                    analysis           ordered sequence of  first event through the
                                       clicks, requests,    final outcome in one
                                       responses and UI     timeline.
                                       changes for an       
                                       interaction.         

  NET-14            Sensitive data     Exclude or redact    Tests prove secrets and
                    redaction          credentials,         sensitive fields are not
                                       authorization        persisted or shown in
                                       headers, cookies,    the UI.
                                       payment details and  
                                       sensitive            
                                       request/response     
                                       bodies.              

  NET-15            Network evidence   Display filtered     Authorized reviewer can
                    viewer             request/response     inspect method, safe
                                       metadata in replay   URL, status, duration
                                       and finding details. and correlation
                                                            references.

  NET-16            Network-aware      Allow findings to    Every network-based
                    findings           use network evidence finding links to the
                                       alongside            exact request/event IDs
                                       screenshots, DOM and supporting it.
                                       action events.       

  NET-17            Configurable       Configure which      Static assets/noisy
                    capture policy     requests are         endpoints can be
                                       captured, ignored or filtered; essential
                                       redacted.            application requests
                                                            remain available for
                                                            analysis.

  NET-18            Network capture    Ensure telemetry     A telemetry error is
                    failure isolation  collection failures  logged as an
                                       do not crash the     agent/observability
                                       browser agent.       issue and is not
                                                            reported as a website UX
                                                            defect.
  ----------------------------------------------------------------------------------

### 15.6 Required event model

Use Playwright's browser instrumentation rather than attempting to
scrape or visually inspect the browser developer-tools Network tab.

Use Playwright events/APIs such as: - `page.on("request", ...)` -
`page.on("response", ...)` - `page.on("requestfailed", ...)` -
`page.on("console", ...)` - `page.on("pageerror", ...)` -
`page.on("requestfinished", ...)` where appropriate - locator/page click
instrumentation or the existing action execution layer

The exact implementation must match the Playwright version and current
agent lifecycle.

Suggested logical event fields:

**Interaction event** - `event_id` - `run_id` - `persona_run_id` -
`step_id` - `interaction_group_id` - `event_type`: click, submit, fill,
navigation, visible_feedback - `timestamp` - `target_selector` -
`target_role` - `target_accessible_name` - `page_url` - `result` -
`screenshot_reference`

**Network event** - `network_event_id` - `run_id` - `persona_run_id` -
`step_id` - `interaction_group_id` - `request_id` - `timestamp` -
`event_type`: request, response, request_failed, request_finished -
`method` - `sanitized_url` - `resource_type` - `status_code` where
available - `duration_ms` where measurable - `failure_category` -
`redacted_metadata`

Use an interaction group/correlation identifier to associate a logical
submit action with subsequent clicks and network activity. Correlation
may use timing, initiator/URL/method and the active action context.
Record uncertainty rather than claiming exact causality when the browser
cannot establish it.

### 15.7 Fifth-click / delayed-submit detection scenario

The agent must be able to detect this sequence:

1.  User clicks Submit for the first time.
2.  Browser sends request R1.
3.  Server returns success, or the request completes.
4.  UI confirmation is delayed or missing.
5.  Submit remains enabled or does not visibly indicate progress.
6.  User clicks Submit again.
7.  Requests R2, R3, R4 and R5 may be sent.
8.  Backend may create duplicate records if the endpoint is not
    idempotent.
9.  UI eventually displays a confirmation, possibly after multiple
    records have already been created.

Expected analysis: - Count clicks in the logical submit sequence. -
Count correlated requests. - Record each request's method, sanitized
endpoint, status and duration. - Measure first-click-to-feedback
latency. - Identify whether the control showed a loading/disabled
state. - Identify whether the response was successful, failed or
unknown. - Detect repeated equivalent requests. - Report potential
duplicate side effects with evidence. - Recommend both frontend and
backend fixes.

Potential remediation suggestions: - Disable the submit control while a
submission is in progress. - Show immediate, accessible loading/progress
feedback. - Prevent repeated client-side submission. - Use an
idempotency key for operations that must not be duplicated. - Enforce
appropriate server-side uniqueness/idempotency. - Return a clear
response and display a success/error state. - Ensure retries do not
create additional side effects.

**Important distinction:** Playwright can observe clicks and browser
network traffic, but it cannot by itself prove that five database rows
were inserted. To confirm duplicate persistence, use controlled demo-app
database instrumentation, a test API, or a verifiable application
state/query. Otherwise label the finding as a potential duplicate
submission/side-effect risk.

### 15.8 Acceptance scenario

Create a planted demo defect: - Submit button remains enabled while the
request is pending. - Server response or UI confirmation is deliberately
delayed. - Repeated clicks trigger multiple equivalent POST requests. -
Demo backend can optionally record the number of created records for
ground-truth verification.

Acceptance criteria: 1. Agent records the first click and subsequent
clicks in order. 2. Agent captures all correlated requests and
responses. 3. Agent calculates click-to-response and
click-to-visible-feedback latency. 4. Agent detects repeated equivalent
submissions. 5. Agent distinguishes confirmed duplicate records from
suspected duplicate side effects. 6. Finding contains a complete
evidence timeline and suggested frontend/backend fixes. 7. Replay can
navigate from the finding to the first click and through the final
response/UI state. 8. A corrected V2 disables/guards repeated submission
and displays timely feedback. 9. Retest demonstrates that repeated
clicks no longer create duplicate side effects, using verifiable demo
backend state.

------------------------------------------------------------------------

## Module M15 --- Cross-Persona Issue Aggregation and Recommendation Agent

**Purpose:** Combine evidence from multiple personas into a consolidated
view of common UX problems. Each persona may experience or describe the
same underlying issue differently. A separate aggregation component
should identify common root issues, distinguish persona-specific impacts
and recommend the most valuable fixes.

This component is a **batch synthesis/aggregation agent**, not another
browser agent. It should not continuously call an LLM after every click
or every observation.

### 15.9 Features

  ---------------------------------------------------------------------------------------------
  ID                Feature            Description            Acceptance criteria
  ----------------- ------------------ ---------------------- ---------------------------------
  AGG-01            Cross-persona      Collect findings and   Aggregator receives only
                    evidence           observations from all  persisted, authorized evidence
                    collection         persona runs in a      from the campaign.
                                       campaign.              

  AGG-02            Common issue       Identify findings that Related findings are grouped with
                    identification     likely describe the    source IDs preserved; uncertain
                                       same underlying        matches remain separate or are
                                       UI/component problem.  flagged for review.

  AGG-03            Persona-specific   Preserve how each      Consolidated issue shows affected
                    impact             persona experiences    twins and each distinct
                                       the common issue       impact/evidence trail.
                                       differently.           

  AGG-04            Frequency          Calculate how many     Counts use unique persona runs
                    calculation        personas/runs          and source findings; duplicate
                                       encountered an issue.  events from one persona are not
                                                              misrepresented as multiple users.

  AGG-05            Common issue       Rank common issues     Ranking formula is documented,
                    ranking            using severity, number reproducible and exposes
                                       of affected personas,  contributing factors.
                                       journey importance and 
                                       evidence confidence.   

  AGG-06            Root-cause         Suggest a common       Hypothesis is labelled as an
                    hypothesis         underlying cause       inference and includes supporting
                                       across related         and conflicting evidence.
                                       observations.          

  AGG-07            Consolidated       Produce one            Recommendation links to all
                    recommendation     prioritized            contributing findings and
                                       remediation            identifies the affected UI
                                       recommendation for a   component/page.
                                       cluster of related     
                                       findings.              

  AGG-08            Persona divergence Highlight issues that  Aggregation does not hide
                                       affect only one        minority/accessibility-specific
                                       persona or affect      issues merely because they are
                                       personas differently.  less frequent.

  AGG-09            Reviewer           Allow reviewer to      Reviewer action persists;
                    validation         accept/reject a        original findings and evidence
                                       cluster or edit its    remain intact.
                                       grouping.              

  AGG-10            Batch processing   Run synthesis after a  Aggregation is not invoked for
                                       campaign or when       every click/event; repeated
                                       sufficient new         unchanged inputs do not trigger
                                       evidence is available. unnecessary LLM calls.

  AGG-11            Incremental        Reuse prior clusters   New evidence updates affected
                    aggregation        and process only       clusters without duplicating all
                                       new/changed findings   prior findings.
                                       where safe.            

  AGG-12            Aggregation        Record source run IDs, Every summary can be traced to
                    provenance         persona-run IDs,       its source evidence and
                                       finding IDs,           aggregation version.
                                       algorithm/version and  
                                       timestamp.             

  AGG-13            Cost control       Prefer deterministic   LLM call count and token use are
                                       grouping/scoring and   measured; deterministic cases do
                                       use the LLM only for   not require an LLM call.
                                       ambiguous clustering   
                                       or explanation.        

  AGG-14            Cluster lifecycle  Track open, accepted,  Cluster state changes do not
                                       rejected, resolved and silently rewrite individual
                                       verified cluster state finding review history.
                                       where appropriate.     

  AGG-15            Cross-campaign     Optionally identify    Only comparable, authorized,
                    insights           repeated issues across version-aware evidence is
                                       campaigns for the same combined; stale/fixed issues are
                                       application/project.   not blindly treated as current.
  ---------------------------------------------------------------------------------------------

### 15.10 Aggregation workflow

1.  Each persona completes its own run.
2.  Individual findings and observations are persisted.
3.  Deterministic normalization extracts page, component, rule/category,
    selectors, error text and evidence references.
4.  Deterministic grouping identifies obvious matches.
5.  The aggregator processes the combined campaign evidence once, or
    incrementally when new evidence arrives.
6.  The LLM may explain ambiguous clusters and propose a root-cause
    hypothesis using the evidence supplied.
7.  A ranking service calculates priority using documented factors.
8.  The reviewer validates clusters and recommendations.
9.  The report presents common issues and persona-specific differences.

### 15.11 Example

Three personas submit the same checkout form:

-   Explorer: says the submit action appears unresponsive and clicks
    again.
-   Accessibility Seeker: cannot easily determine whether submission is
    in progress.
-   Quick Decider: clicks multiple times because no confirmation appears
    quickly.

These are different experiences, but they may point to one underlying
issue: **The checkout form provides delayed or insufficient submission
feedback and does not prevent repeated submissions.**

The aggregator should produce: - One consolidated issue cluster. - Three
distinct persona impact descriptions. - The combined click/network
timeline evidence. - Number of unique affected persona runs. - Severity
and priority rationale. - A shared recommendation: provide immediate
accessible progress feedback and enforce idempotent submission. -
Separate evidence links for each persona.

Do not collapse unrelated accessibility problems into a common issue
just because they occur on the same page.

### 15.12 Priority model

Start with a transparent deterministic score. Candidate factors: -
Severity. - Number/proportion of unique persona runs affected. - Journey
criticality. - Evidence confidence. - Whether the issue blocks task
completion. - Accessibility impact.

Document weights and normalization before using the score. Do not allow
frequency alone to outrank a severe issue affecting one accessibility
persona. Keep critical accessibility barriers visible even when they are
not common.

------------------------------------------------------------------------

# 16. Additional data model requirements

Inspect the actual database and existing Store contracts before creating
tables. The following are logical entities; reuse existing structures
when equivalent.

## 16.1 Human knowledge items

Suggested logical table: `knowledge_items`

Fields: - `id` - `workspace_id` - `project_id` - `application_id` -
`environment_id` - `application_version` - `journey_id` - `run_id` -
`persona_run_id` - `step_id` - `finding_id` - `item_type` - `title` -
`content` - `status` - `source_type` - `author_id` - `supersedes_id` -
`created_at` - `updated_at`

Add indexes for project/application/status/type/time and source
references as justified by actual queries.

## 16.2 Interaction events

Suggested logical table: `interaction_events`

Fields: - `id` - `run_id` - `persona_run_id` - `step_id` -
`interaction_group_id` - `event_type` - `target_metadata` - `page_url` -
`event_timestamp` - `result` - `screenshot_reference` - `created_at`

## 16.3 Network events

Suggested logical table: `network_events`

Fields: - `id` - `run_id` - `persona_run_id` - `step_id` -
`interaction_group_id` - `request_id` - `event_type` - `method` -
`sanitized_url` - `resource_type` - `status_code` - `duration_ms` -
`failure_category` - `safe_metadata` - `event_timestamp` - `created_at`

Do not persist raw cookies, authorization headers, credentials, payment
data or unrestricted request/response bodies.

## 16.4 Issue clusters

Suggested logical table: `issue_clusters`

Fields: - `id` - `project_id` - `application_id` - `campaign_id` or
`run_group_id` - `title` - `summary` - `root_cause_hypothesis` -
`priority_score` - `priority_factors` - `status` -
`aggregation_version` - `review_status` - `created_at` - `updated_at`

## 16.5 Cluster membership

Suggested logical table: `issue_cluster_members`

Fields: - `id` - `cluster_id` - `finding_id` - `persona_run_id` -
`membership_confidence` - `created_at`

A finding may be associated with a cluster without losing its original
identity, review history or evidence.

## 16.6 Aggregation runs

Suggested logical table: `aggregation_runs`

Fields: - `id` - `campaign_id` or `run_group_id` - `status` -
`input_fingerprint` - `aggregation_version` - `model/provider` where
applicable - `llm_call_count` - `token_usage` where available -
`started_at` - `completed_at` - `error`

Use an input fingerprint or equivalent idempotency mechanism to avoid
reprocessing unchanged evidence unnecessarily.

------------------------------------------------------------------------

# 17. Additional API capability requirements

Map these to existing routes and naming conventions. Avoid duplicating
existing endpoints.

## 17.1 Human knowledge

  -------------------------------------------------------------------------------------------
  Method                  Logical path                                Purpose
  ----------------------- ------------------------------------------- -----------------------
  GET                     `/api/projects/{project_id}/knowledge`      Search/list project
                                                                      knowledge

  POST                    `/api/projects/{project_id}/knowledge`      Create tester note or
                                                                      handoff

  GET                     `/api/knowledge/{id}`                       Retrieve knowledge item

  PATCH                   `/api/knowledge/{id}`                       Update status/content
                                                                      with audit history

  GET                     `/api/projects/{project_id}/known-issues`   List known issues

  POST                    `/api/findings/{finding_id}/notes`          Add a note to a finding
  -------------------------------------------------------------------------------------------

## 17.2 Network and interaction evidence

  -------------------------------------------------------------------------------------------
  Method                  Logical path                               Purpose
  ----------------------- ------------------------------------------ ------------------------
  GET                     `/api/runs/{id}/network-events`            List sanitized network
                                                                     events

  GET                     `/api/runs/{id}/interaction-events`        List interaction events

  GET                     `/api/runs/{id}/interactions/{group_id}`   Retrieve one
                                                                     click/request/feedback
                                                                     sequence
  -------------------------------------------------------------------------------------------

## 17.3 Aggregation

  -----------------------------------------------------------------------------------
  Method                  Logical path                        Purpose
  ----------------------- ----------------------------------- -----------------------
  POST                    `/api/runs/{id}/aggregate`          Trigger
                                                              campaign/run-group
                                                              synthesis when
                                                              appropriate

  GET                     `/api/runs/{id}/issue-clusters`     List consolidated issue
                                                              clusters

  GET                     `/api/issue-clusters/{id}`          Retrieve cluster and
                                                              contributing evidence

  PATCH                   `/api/issue-clusters/{id}/review`   Accept/reject/edit
                                                              cluster review state
  -----------------------------------------------------------------------------------

All endpoints require the same authorization, project scoping,
validation and error-handling standards as the existing API.

------------------------------------------------------------------------

# 18. Revised implementation priorities

The new features are important, but the team must implement them in
dependency order.

## P0 --- Mandatory hackathon demo

-   Three personas complete one journey.
-   Screenshot-backed replay.
-   Usability and accessibility findings.
-   Prioritized report with fixes.
-   Human review of findings.

## P1 --- High-value differentiators

-   Persistent digital twin identities and versions.
-   Human tester knowledge base and next-session handoff.
-   Behaviour observations and validated memory.
-   Browser interaction event timeline.
-   Playwright network request/response capture.
-   Repeated-submit and delayed-feedback detection.
-   Cross-persona issue aggregation.
-   Consolidated recommendation with persona-specific evidence.

## P2 --- Bonus

-   Before/after application comparison.
-   Journey abandonment heatmap.
-   Jira export.
-   Advanced cross-campaign analytics.

## 18.1 Revised implementation phases

### Phase A --- Repository audit and baseline

-   Inspect current code and tests.
-   Map all feature IDs to implementation status.
-   Stabilize the mandatory three-persona journey.
-   Confirm current step/screenshot/network instrumentation
    capabilities.

### Phase B --- Event and evidence foundation

-   Define interaction event contract.
-   Add Playwright request/response/failure/console capture.
-   Correlate clicks with requests and UI feedback.
-   Add redaction and filtering.
-   Persist events through Store.
-   Test repeated submissions using a controlled demo backend.

### Phase C --- Human knowledge continuity

-   Implement project-scoped tester notes and known issues.
-   Preserve review decisions and handoffs.
-   Build pre-test briefing retrieval.
-   Link new findings to existing issues where justified.
-   Test a Day 1 / Day 2 continuity scenario.

### Phase D --- Persistent digital twins

-   Implement twin registry and immutable versions.
-   Snapshot twins in runs.
-   Extract observations and metrics.
-   Implement accepted-history context retrieval.
-   Verify that rejected/pending memories do not become established
    facts.

### Phase E --- Cross-persona aggregation

-   Normalize findings.
-   Deterministically group obvious duplicates.
-   Build issue clusters and membership.
-   Run batch synthesis once per campaign or incrementally.
-   Rank issues with a transparent score.
-   Preserve minority/accessibility-specific issues.
-   Add human cluster review.

### Phase F --- UX analysis, reports and frontend integration

-   Connect network evidence to findings and replay.
-   Complete findings review.
-   Add campaign summary and comparison.
-   Freeze API contracts.
-   Build/complete frontend screens.

### Phase G --- End-to-end demonstration

Demonstrate: 1. A human tester records an issue and review note on
Day 1. 2. Three digital twins run the same checkout journey. 3.
Playwright records the click-to-network-to-UI sequence. 4. The demo app
delays confirmation and permits repeated submission. 5. PersonaPilot
detects the repeated clicks/requests and explains the possible duplicate
side effect. 6. The aggregation agent combines the three persona
experiences into one common issue while preserving each persona's
evidence. 7. The reviewer accepts the issue and records the fix
recommendation. 8. On Day 2, the agent retrieves the previous human note
and issue history before testing. 9. The corrected application is
retested. 10. The system verifies whether duplicate submissions and
delayed feedback were actually fixed.

------------------------------------------------------------------------

# 19. Additional test and safety requirements

### Human knowledge tests

-   A note created on Day 1 is available on Day 2.
-   Project A notes never appear in Project B context.
-   Rejected findings remain auditable.
-   A changed application version causes re-evaluation rather than blind
    suppression.
-   Old fixes are not assumed verified without evidence.
-   Memory retrieval is bounded and source-linked.

### Network instrumentation tests

-   First through fifth clicks are recorded in chronological order.
-   Requests and responses are correlated to the correct interaction
    group.
-   Delayed response and delayed visible feedback are measured
    separately.
-   HTTP success is not treated as proof of a database write.
-   Failed requests are not classified as successful submissions.
-   Credentials and sensitive data are redacted.
-   Network instrumentation failure does not crash the runner.

### Aggregation tests

-   Same issue described differently by three personas is consolidated
    when evidence supports it.
-   Distinct issues on the same page are not merged merely because they
    share a URL.
-   Frequency counts unique persona runs, not raw click count.
-   Accessibility-specific minority findings remain visible.
-   Aggregation is idempotent for unchanged input.
-   New evidence updates a cluster without losing original findings.
-   Reviewer rejection of a cluster does not delete source findings.
-   LLM usage is bounded and measured.

### Demo ground-truth tests

The demo shop should expose a controlled way to verify whether repeated
submissions created duplicate records. Use a test-only database count or
controlled test endpoint. Do not infer database writes solely from
browser request count.

------------------------------------------------------------------------

# 20. Updated definition of done

In addition to the original definition of done, these new capabilities
are complete only when:

1.  Human tester notes and reviews persist across sessions.
2.  The next run retrieves relevant previous knowledge before execution.
3.  The agent can link repeated findings to known issues without blindly
    suppressing new evidence.
4.  Playwright records relevant clicks, requests, responses and UI
    feedback with timestamps.
5.  A repeated-submit scenario can be reproduced and detected.
6.  Duplicate side-effect claims are supported by controlled
    server/database evidence or explicitly labelled as suspected.
7.  A cross-persona aggregation process combines common issues while
    preserving persona-specific evidence.
8.  The aggregation process runs in batches/incrementally rather than
    making an LLM call for every event.
9.  Recommendations are ranked transparently and do not hide severe
    minority/accessibility issues.
10. Tests verify memory continuity, network correlation, redaction,
    aggregation and regression behaviour.
11. Documentation and feature implementation matrix reflect the actual
    tested state.

**Updated product objective:** PersonaPilot should not merely simulate
users and report isolated UX defects. It should preserve human QA
knowledge, observe the full browser interaction/network lifecycle,
recognize recurring issues across different personas, and carry
validated knowledge into future testing sessions---without repeatedly
rediscovering the same issues or making unsupported assumptions.
