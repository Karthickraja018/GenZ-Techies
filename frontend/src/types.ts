// Shapes returned by the FastAPI backend (see the running server's /docs).

export type RunStatus = "queued" | "running" | "analyzing" | "done" | "failed" | "cancelled";
export type Outcome = "completed" | "abandoned" | "blocked" | "error";
export type Band = "critical" | "high" | "medium" | "low";
export type ReviewStatus = "pending" | "accepted" | "rejected";
export type Level = "low" | "medium" | "high";

export interface Status {
  store: string;
  llm_lanes: { name: string; model: string; rpm: number }[];
  token_required: boolean;
  worker_enabled: boolean;
  shop_versions: string[];
  max_active_runs: number;
  token_budget: number;
}

/** `/api/llm`: this workspace's API keys and the supported models. Secrets are never included. */
export interface LlmKey {
  id: string | null; // null: the server's environment key
  source: "workspace" | "server";
  label: string;
  hint: string | null;
  enabled: boolean;
  readable: boolean;
  added_by: string | null;
  created_at: number | null;
  state: {
    requests: number;
    last_used: number | null;
    last_error: string | null;
    invalid: boolean;
    resting: { model: string; seconds: number }[];
  } | null;
}

export interface LlmProvider {
  id: string;
  name: string;
  key_env: string;
  key_url: string;
  limit_scope: string;
  billing: string;
  vision: boolean; // has a model that reads screenshots
  keys: LlmKey[];
}

/** Requests that carry a screenshot, and requests without one. */
export type LlmKind = "image" | "text";

export interface LlmModel {
  lane: string;
  model: string;
  provider: string;
  vision: boolean;
  rpm: number;
  tpm: number;
  roles: string[];
  ready: boolean;
}

export interface LlmSetup {
  can_store: boolean;
  providers: LlmProvider[];
  models: LlmModel[];
  /** The primary provider per kind of request; null: no preference. */
  routing: Record<LlmKind, string | null>;
  /** Lane names in the order tried, keyed by primary provider id or "default". */
  routes: Record<LlmKind, Record<string, string[]>>;
}

export interface LlmKeyCheck {
  ok: boolean;
  message: string;
  available: string[];
  missing: string[];
}

export interface Persona {
  id: string;
  name: string;
  goal_style: string;
  experience_level: string;
}

export interface Journey {
  id: string;
  name: string;
  goal: string;
  start_path: string;
  expected_max_pages: number;
  reference_actions: number;
  direct_path: string[];
  success: { url_contains: string; js?: string };
}

export interface PersonaSummary {
  persona: string;
  journey: string;
  outcome: Outcome | null;
  reason: string;
  steps: number;
  duration_s: number;
}

export interface Run {
  run_id: string;
  status: RunStatus;
  request: {
    journey: string;
    version: string;
    personas: string[];
    project_id?: string | null;
    twins?: string[];
    journey_snapshot?: { name: string };
    use_history?: boolean;
    twin_snapshots?: Record<
      string,
      {
        persona: { name: string; twin: { version: number } };
        context: { patterns: unknown[] } | null;
        history_status: string;
      }
    >;
  };
  summary: PersonaSummary[];
  finding_count: number | null;
  error: string | null;
  created_at: number;
  finished_at: number | null;
}

export interface RunListItem extends Omit<Run, "summary"> {
  summary: PersonaSummary[];
  personas: string[];
  completed: number;
  findings: number | null;
}

export interface Step {
  step: number;
  url: string;
  url_after?: string;
  action: string;
  result?: string;
  target_name?: string | null;
  value?: string | null;
  reason?: string;
  expected_result?: string;
  confidence?: number;
  clarity?: number | null;
  friction_note?: string;
  errors_visible?: string[];
  new_errors?: string[];
  no_visible_change?: boolean;
  ms?: number;
  llm?: { lane: string; model?: string; tokens?: number | null; history_patterns?: number };
  saw_image?: boolean;
  focus?: { visible: boolean; tag: string; name: string } | null;
  /** "unreachable": a keyboard-only participant could not move focus to the control with Tab. */
  keyboard?: string;
  tab_presses?: number;
  mouse_only_control?: boolean;
  left_site?: string;
  a11y?: {
    axe?: string[];
    tab_walk?: {
      tab_stops_reached: number;
      controls_listed: number;
      no_visible_focus_indicator: string[];
      keyboard_trap: boolean;
      not_reachable_by_tab: string[];
    };
  };
  screenshot?: string;
  screenshot_url?: string;
  screenshot_after_url?: string;
}

export interface PersonaReplay extends PersonaSummary {
  events: Step[];
}

export interface ReviewEntry {
  status: ReviewStatus;
  comment: string;
  reviewer: string;
  at: number;
}

export interface Finding {
  id: string;
  key: string;
  title: string;
  category: string;
  severity: Band;
  severity_rationale: string;
  journey: string;
  page: string;
  element: string;
  personas: string[];
  detail: string;
  evidence: { persona: string; step: number; url: string; screenshot: string | null; screenshot_url?: string }[];
  explanation: string;
  suggested_fix: string;
  business_impact_note: string;
  model: string;
  agreement?: { seen: number; of: number };
  verification?: {
    verdict: "kept" | "revised" | "dropped" | "not checked";
    reason: string;
    model?: string;
    step?: number;
    removed_participants?: string[];
    by_participant?: Record<string, { verdict: string; reason: string; step: number }>;
  };
  /** The Jira issue this finding was exported to, if any. */
  jira?: { key: string; url: string };
  priority: number;
  priority_band: Band;
  review_status: ReviewStatus;
  review_comment: string;
  reviewer: string | null;
  reviewed_at: number | null;
  review_history: ReviewEntry[];
}

export interface FindingsReport {
  models: string[];
  total_findings: number;
  findings: Finding[];
  warnings: string[];
  notes?: string[];
  discarded?: Finding[];
  samples?: number;
  participants_analysed: number;
  without_screenshots: string[];
}

export interface LlmUsageSession {
  kind: "run" | "reanalysis";
  started_at: number;
  budget: number;
  spent: number;
  share: number;
  calls: number;
  failed: number;
  cached: number;
  screen_notes: number;
  counters: Record<string, number>;
  by_task: Record<string, { calls: number; failed: number; tokens: number; cached: number; images: number }>;
}

export interface LlmUsage {
  sessions: LlmUsageSession[];
  screen_notes: Record<string, { note: string; page: string; by: string; model: string }>;
}

export interface RunMetrics {
  personas: number;
  journey_completion_rate: number;
  total_findings: number;
  reviewed: number;
  finding_acceptance_rate: number | null;
}

export interface TwinProfile {
  name: string;
  description: string;
  experience_level: "beginner" | "intermediate" | "expert";
  goals: { primary: string; secondary: string[]; success_conditions: string[] };
  abilities: {
    technical_literacy: Level;
    reading_ability: Level;
    accessibility_needs: string[];
    interaction: string[];
  };
  tendencies: { exploration: Level; reading: Level; error_recovery: Level; patience: number; decision_style: string };
  browser: { viewport: { width: number; height: number }; zoom: number; keyboard_only: boolean };
  limits: { max_steps: number; max_same_action: number };
  preferences: Record<string, boolean>;
  constraints: Record<string, boolean>;
}

export interface Twin {
  id: string;
  source: string;
  current_version: number;
  profile: TwinProfile;
  created_at: number;
  updated_at: number;
}

export interface TwinVersion {
  twin_id: string;
  version: number;
  profile: TwinProfile;
  change_reason: string;
  observation_ids: string[];
  created_at: number;
}

export interface Observation {
  id: string;
  twin_id: string;
  twin_version: number;
  run_id: string;
  journey: string;
  shop_version: string;
  observation_type: string;
  pattern: string;
  kind: "measured" | "inferred";
  page: string;
  element: string | null;
  step_ids: number[];
  evidence: string[];
  evidence_urls: string[];
  measurement: Record<string, unknown>;
  confidence: number;
  validation_status: ReviewStatus;
  reviews: { decision: string; reason: string; reviewer: string; at: number }[];
  created_at: number;
}

export interface TwinMetricRow {
  run_id: string;
  journey: string;
  shop_version: string;
  twin_version: number;
  history_used: boolean;
  created_at: number;
  metrics: Record<string, unknown> & { status: string; outcome: string };
}

export interface Proposal {
  id: string;
  base_version: number;
  trait: string;
  current: string | number;
  proposed: string | number;
  explanation: string;
  observation_ids: string[];
  runs: number;
  confidence: number;
  status: "pending" | "approved" | "rejected";
  reason?: string;
  reviewer?: string;
  decided_at?: number;
  new_version?: number;
}

export interface Project {
  id: string;
  name: string;
  description: string;
  client_label: string;
  archived: boolean;
  created_at: number;
  updated_at: number;
  run_count: number;
  last_run_at: number | null;
  notify_emails?: string[];
  notify_on?: "done" | "failed" | "both";
}

export type Counts<K extends string> = Record<K, number>;

export interface Dashboard {
  projects: { active: number; archived: number } | null;
  twins: number | null;
  runs: { total: number; by_status: Counts<RunStatus>; persona_outcomes: Counts<Outcome> };
  findings: { runs_counted: number; total: number; by_band: Counts<Band>; by_review: Counts<ReviewStatus> };
  pending_findings: {
    run_id: string;
    id: string;
    title: string;
    severity: Band;
    priority: number;
    priority_band: Band;
    page: string;
  }[];
  pending_observations: { total: number; items: ObservationBrief[] } | null;
  highlights: ObservationBrief[];
  recent_runs: {
    run_id: string;
    status: RunStatus;
    created_at: number;
    journey: string;
    journey_name?: string;
    version: string;
    project_id: string | null;
    project_name: string | null;
    outcomes: Counts<Outcome>;
    finding_count: number | null;
  }[];
  activity: { type: string; at: number; label: string; run_id?: string; twin_id?: string; project_id?: string; finding_id?: string }[];
  scope: string;
  warnings: string[];
}

export interface ObservationBrief {
  id: string;
  twin_id: string;
  twin_name: string;
  run_id: string;
  observation_type: string;
  pattern: string;
  kind: "measured" | "inferred";
  page: string;
  element: string | null;
  confidence: number;
  created_at: number;
}

export interface Analytics {
  /** Builds and versions of finished runs, for the version filter. */
  versions: string[];
  runs_counted: number;
  persona_runs: number;
  personas: string[];
  outcomes: Counts<Outcome>;
  eligible: number;
  completion_rate: number | null;
  by_persona: (Counts<Outcome> & {
    persona: string;
    runs: number;
    eligible: number;
    completion_rate: number | null;
    avg_steps_completed: number | null;
    avg_duration_s_completed: number | null;
  })[];
  findings: {
    runs_counted: number;
    total: number;
    by_band: Counts<Band>;
    by_category: Record<string, number>;
    by_review: Counts<ReviewStatus>;
  };
  heatmaps: {
    journey: string;
    name: string;
    /** Addresses the counted runs actually visited. */
    base_urls: string[];
    eligible_persona_runs: number;
    stopped: number;
    pages: {
      page: string;
      reached: number;
      stopped: number;
      rate: number;
      contributors: { run_id: string; persona: string; outcome: Outcome; reason: string; step: number }[];
    }[];
  }[];
  definitions: Record<string, string>;
  note: string;
  source: string;
}

export interface CompareSide {
  outcome: Outcome;
  metrics: Record<string, unknown> | null;
  twin_version: number | null;
  history_patterns_applied: number;
  accepted_observations: string[];
}

export interface Comparison {
  run_a: string;
  run_b: string;
  comparable: boolean;
  warnings: string[];
  twins: { persona: string; a: CompareSide; b: CompareSide; delta: Record<string, number | null> }[];
  findings: {
    only_in_a: BriefFinding[];
    only_in_b: BriefFinding[];
    in_both: number;
  } | null;
  note: string;
}

export interface BriefFinding {
  key: string;
  page: string;
  title: string;
  severity: Band;
  personas: string[];
}

export interface Environment {
  id: string;
  name: string;
  base_url: string;
  /** Other hosts the participant may visit; leaving the site and these ends the session. */
  allowed_hosts?: string[];
  /** Equal for two addresses of the same website. */
  site: string;
}

export interface Application {
  id: string;
  name: string;
  description: string;
  project_id: string | null;
  environments: Environment[];
  archived: boolean;
  created_at: number;
  /** Set when this record was grouped into another one for the same website. */
  merged_into?: string;
}

/** Records that point at the same website, and the one they are grouped into. */
export interface DuplicateGroup {
  keep: Application;
  others: Application[];
}

/** `POST /api/quick-start/target`: the application and project to use, added if they did not exist. */
export interface QuickTarget {
  application: Application | null;
  environment_id: string | null;
  project: { id: string; name: string } | null;
  created: { application: boolean; project: boolean };
}

export interface JourneyDef extends Journey {
  source: "builtin" | "custom";
  version: number;
  active: boolean;
  application_id: string;
  test_data: Record<string, string>;
  max_steps: number;
  success: { url_contains: string; js?: string; text_contains?: string; selector?: string };
  history?: { version: number; change_reason: string; created_at: number; created_by?: string; goal?: string }[];
}

export interface Preflight {
  ok: boolean;
  url: string;
  status?: number;
  ms?: number;
  reason?: string;
}

export interface KnowledgeEntry {
  id: string;
  item_type: "tester_note" | "known_issue" | "fix_note" | "handoff" | "verification";
  title: string;
  content: string;
  status: string;
  severity: Band | null;
  owner: string;
  app_version: string;
  journey_id: string | null;
  page: string;
  run_id: string | null;
  finding_id: string | null;
  finding_key?: string;
  source_type: string;
  author: { id: string; name: string };
  created_at: number;
  updated_at: number;
  revisions: { at: number; by: { name: string }; reason: string; changes: Record<string, [unknown, unknown]> }[];
  evidence: { run_id: string; finding_id: string; version: string; at: number }[];
  absent_in: { run_id: string; version: string; at: number }[];
  verification?: { run_id: string | null; reviewer_confirmed: boolean; by: { name: string }; at: number };
}

export interface Briefing {
  status: string;
  text: string;
  chars?: number;
  items: { kind: string; id: string; title: string; status: string; source_type: string; text: string; run_id?: string; finding_id?: string }[];
}

export interface NetworkEvent {
  id: string;
  persona: string;
  type: "request" | "response" | "request_failed" | "navigation";
  t: number;
  step: number;
  method?: string;
  url: string;
  resource_type?: string;
  status?: number;
  duration_ms?: number;
  correlation?: string;
  failure_category?: string;
  request_id?: string;
}

export interface Cluster {
  id: string;
  title: string;
  key: string[];
  members: { finding_id: string; title: string; page: string; personas: string[]; severity: Band }[];
  removed_members?: Cluster["members"];
  personas: string[];
  pages: string[];
  frequency: { participants: number; of: number };
  impacts: Record<string, { findings: string[]; summary: string; outcome: Outcome | null; evidence: { finding_id: string; step: number }[] }>;
  priority_score: number;
  root_cause_hypothesis: string | null;
  hypothesis_source: string | null;
  recommendation: string;
  divergence: string | null;
  accessibility_specific: boolean;
  review_status: string;
  review_history: { status: string; comment: string; by: { name: string }; at: number }[];
}

export interface AuditEvent {
  id: string;
  created_at: number;
  actor: { name: string };
  action: string;
  resource: string;
  detail: string;
}

/** `POST /api/applications/{id}/environments/{env}/scan`: a read-only look at the site, to draft a journey from. */
export interface ScannedPage {
  path: string;
  title: string;
  headings: string[];
  forms: { fields: { name: string; type: string }[]; submit: string }[];
  links: { path: string; text: string }[];
  buttons: string[];
}

export interface SiteScan {
  ok: boolean;
  reason?: string;
  start?: string;
  pages: ScannedPage[];
  notes?: string[];
  seconds?: number;
}

export interface JourneyDraft {
  name: string;
  goal: string;
  start_path: string;
  finish_path: string;
  success: { url_contains: string; text_contains: string; selector: string };
  test_data: Record<string, string>;
  max_steps: number;
  expected_max_pages: number | null;
  explanation: string;
}

export interface SuccessCheck {
  ok: boolean;
  matched: boolean;
  url: string;
  failed: string[];
  reason?: string;
}

export interface RunSummaryData {
  run_id: string;
  status: RunStatus;
  journey_name: string;
  version: string;
  application: string | null;
  base_url: string | null;
  created_at: number;
  finished_at: number | null;
  duration_s: number | null;
  tokens: number | null;
  completion: { completed: number; eligible: number; errors: number; rate: number | null };
  personas: { persona: string; outcome: string; reason: string; steps: number | null; duration_s: number | null }[];
  findings: {
    total: number;
    by_band: Record<"critical" | "high" | "medium" | "low", number>;
    top: { id: string; title: string; page: string; severity: string; priority: number; priority_band: string; review_status: string }[];
    pending_review: number;
  };
  stopped_pages: { page: string; stopped: number }[];
  previous: { run_id: string; version: string; completion_rate: number | null; finding_count: number | null; completion_change: number | null } | null;
  rerun_of: string | null;
  verdict: string;
  note: string;
}

export interface FixVerificationData {
  run_id: string;
  original_run_id: string;
  fixed: FixRow[];
  still_present: FixRow[];
  new: FixRow[];
  note: string;
}
export interface FixRow {
  key: string;
  id?: string;
  title: string;
  page: string;
  severity: string;
  priority_band?: string;
}
