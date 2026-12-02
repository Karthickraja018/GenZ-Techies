import { useEffect, useRef, type ReactNode } from "react";
import { Link, useParams, useSearchParams } from "react-router";
import { asset } from "../api";
import { useApi, useNames } from "../hooks";
import { Icon } from "../icons";
import type { FindingsReport, NetworkEvent, PersonaReplay, Run, Step } from "../types";
import { Badge, Card, Empty, isActive, Load, Page, Screenshot, Table, Tabs, Tag, words } from "../ui";

/** Our own failures look different from problems the participant met in the application. */
function problem(s: Step): { tone: "tool" | "friction"; text: string } | undefined {
  if (s.action === "invalid_decision") return { tone: "tool", text: "Tool or LLM error" };
  if (s.result?.startsWith("stale")) return { tone: "tool", text: "Page changed while deciding; nothing was pressed" };
  if (s.result?.startsWith("failed")) return { tone: "friction", text: "Action failed" };
  if (s.new_errors?.length) return { tone: "friction", text: "Error message appeared" };
  if (s.no_visible_change) return { tone: "friction", text: "No visible change" };
  if (s.result === "blocker") return { tone: "friction", text: "Participant gave up" };
  if (s.result === "premature_finish") return { tone: "friction", text: "Believed finished, but was not" };
  return undefined;
}

const describe = (s: Step) =>
  s.action === "arrived"
    ? "Reached the goal page"
    : `${words(s.action)}${
        s.target_name ? ` "${s.target_name}"` : s.value ? ` "${s.value}"` : s.action === "click" ? " an unnamed control" : ""
      }`;

const path = (url?: string) => url?.replace(/^https?:\/\/[^/]+\/(shop\/)?v\d+\//, "") ?? "-";
const clock = (ms?: number) =>
  ms ? new Date(ms).toLocaleTimeString(undefined, { hour: "2-digit", minute: "2-digit", second: "2-digit", fractionalSecondDigits: 1 } as Intl.DateTimeFormatOptions) : "unavailable";

type Extra = Step & {
  at?: number;
  t_start?: number;
  feedback_ms?: number | null;
  feedback_window_ms?: number;
  control_after?: { disabled: boolean; busy: boolean; text: string } | null;
  network_count?: number;
};
type PersonaExtra = PersonaReplay & {
  console: { t: number; step: number; level: string; text: string }[];
  ground_truth: { orders: number; source: string } | null;
  capture: { stored: number; ignored: number; listener_errors: number } | null;
  blocked_requests: string[];
};

function StepNetwork({ runId, persona, step }: { runId: string; persona: string; step: Extra }) {
  const events = useApi<NetworkEvent[]>(step.network_count ? `/api/runs/${runId}/network-events?persona=${persona}&step=${step.step}` : null);
  const start = step.t_start ?? step.at ?? 0;
  return (
    <Card title="Timing and network">
      <dl className="facts">
        <dt>Time</dt>
        <dd>{clock(step.t_start ?? step.at)}</dd>
        {step.action === "click" && (
          <>
            <dt>Visible response</dt>
            <dd>
              {step.feedback_ms === null || step.feedback_ms === undefined
                ? `none within ${step.feedback_window_ms ?? "?"} ms`
                : `page changed after ${step.feedback_ms} ms`}
            </dd>
            <dt>Control afterwards</dt>
            <dd>
              {step.control_after
                ? `${step.control_after.disabled ? "disabled" : "still enabled"}, ${step.control_after.busy ? "marked busy" : "no busy state"}, label "${step.control_after.text}"`
                : "gone (the page moved on)"}
            </dd>
          </>
        )}
      </dl>
      {!step.network_count ? (
        <p className="muted small">No page, fetch or XHR requests started during this step.</p>
      ) : (
        <Load from={events}>
          {(rows) => (
            <Table label={`Requests during step ${step.step}`} head={["At", "Event", "Request", "Status", "Duration", "Attribution"]}>
              {rows.map((n) => (
                <tr key={n.id}>
                  <td className="num">+{Math.max(0, n.t - start)} ms</td>
                  <td>{words(n.type)}</td>
                  <td>
                    <code>
                      {n.method ?? ""} {n.url}
                    </code>
                  </td>
                  <td>{n.status ?? n.failure_category ?? "-"}</td>
                  <td className="num">{n.duration_ms === undefined ? "-" : `${n.duration_ms} ms`}</td>
                  <td>{n.correlation === "action" ? "during the action" : n.correlation === "between_steps" ? "between steps (uncertain)" : "-"}</td>
                </tr>
              ))}
            </Table>
          )}
        </Load>
      )}
      <p className="muted small">Headers, cookies and bodies are never recorded; sensitive query values are redacted.</p>
    </Card>
  );
}

export default function Replay() {
  const { runId } = useParams();
  const [params, setParams] = useSearchParams();
  const run = useApi<Run>(`/api/runs/${runId}`, (r) => !r || isActive(r.status));
  const active = isActive(run.data?.status);
  const replay = useApi<PersonaReplay[]>(`/api/runs/${runId}/replay`, () => active);
  const findings = useApi<FindingsReport>(run.data?.status === "done" ? `/api/runs/${runId}/findings` : null);
  const name = useNames();

  const people = replay.data ?? [];
  const person = people.find((p) => p.persona === params.get("persona")) ?? people[0];
  const events = person?.events ?? [];
  const found = events.findIndex((e) => e.step === Number(params.get("step")));
  const index = found >= 0 ? found : 0;
  const step = events[index];

  const go = (persona: string, n?: number) =>
    setParams(n === undefined ? { persona } : { persona, step: String(n) }, { replace: true });
  const move = (by: number) => {
    const next = events[index + by];
    if (person && next) go(person.persona, next.step);
  };

  useEffect(() => {
    const key = (e: KeyboardEvent) => {
      if (e.target instanceof HTMLInputElement || e.target instanceof HTMLSelectElement) return;
      if (e.key === "ArrowRight") move(1);
      if (e.key === "ArrowLeft") move(-1);
    };
    window.addEventListener("keydown", key);
    return () => window.removeEventListener("keydown", key);
  });

  // one last load when the run ends, so the final steps are never missed
  const ended = !!run.data && !active;
  const reload = replay.reload;
  useEffect(() => {
    if (ended) reload();
  }, [ended, reload]);

  // keep the selected step visible, and keyboard focus with it
  const timeline = useRef<HTMLOListElement>(null);
  useEffect(() => {
    const current = timeline.current?.querySelector<HTMLButtonElement>('[aria-current="step"]');
    if (!current) return;
    if (timeline.current!.contains(document.activeElement)) current.focus();
    current.scrollIntoView({ block: "nearest" });
  }, [index, person?.persona]);

  // fetch the neighbouring screenshots early, so stepping through does not wait for each one
  const nearby = [events[index + 1], events[index - 1]]
    .flatMap((e) => [e?.screenshot_url, e?.screenshot_after_url])
    .filter(Boolean)
    .join(" ");
  useEffect(() => {
    nearby.split(" ").filter(Boolean).forEach((url) => (new Image().src = asset(url)));
  }, [nearby]);

  const findingsAt = (persona: string, n: number) =>
    findings.data?.findings.filter((f) => f.evidence.some((e) => e.persona === persona && e.step === n)) ?? [];

  return (
    <Page
      title="Journey replay"
      back={{ to: `/runs/${runId}`, label: "Run overview" }}
      intro="Recorded events and screenshots. Replaying never runs the browser or the LLM again."
      actions={
        <>
          <Link className="button" to={`/runs/${runId}`}>
            Run summary
          </Link>
          {run.data?.status === "done" && (
            <Link className="button" to={`/runs/${runId}/findings`}>
              Findings
            </Link>
          )}
        </>
      }
    >
      <Load from={replay}>
        {() =>
          !person ? (
            <Empty>{active ? "No steps recorded yet. This page refreshes automatically." : "No steps were recorded."}</Empty>
          ) : (
            <>
              <Tabs
                label="Participant"
                value={person.persona}
                onChange={(persona) => go(persona)}
                items={people.map((p) => [p.persona, <>{name(p.persona)} <Badge value={p.outcome ?? "running"} /></>] as const)}
              />
              {person.reason && <p className="muted">{person.reason}</p>}
              <ParticipantEvidence person={person as PersonaExtra} />
              <div className="scrub" role="group" aria-label="Step overview">
                {events.map((e, i) => (
                  <button
                    key={e.step}
                    type="button"
                    aria-label={`Go to step ${e.step}`}
                    aria-pressed={i === index}
                    title={`Step ${e.step}: ${describe(e)}`}
                    className={problem(e)?.tone}
                    onClick={() => go(person.persona, e.step)}
                  />
                ))}
              </div>
              <div className="replay">
                <div className="timeline-box">
                <ol className="timeline" aria-label="Timeline" ref={timeline}>
                  {events.map((e, i) => {
                    const issue = problem(e);
                    const linked = findingsAt(person.persona, e.step).length;
                    return (
                      <li key={e.step}>
                        <button
                          aria-current={i === index ? "step" : undefined}
                          className={issue?.tone}
                          onClick={() => go(person.persona, e.step)}
                        >
                          <span className="step-no num">{e.step}</span>
                          <span>
                            {describe(e)}
                            {issue && (
                              <span className="issue">
                                <Icon name={issue.tone === "tool" ? "circle-alert" : "triangle-alert"} size={12} />
                                {issue.text}
                              </span>
                            )}
                            {linked > 0 && (
                              <span className="note-link">
                                {linked} linked finding{linked > 1 ? "s" : ""}
                              </span>
                            )}
                          </span>
                        </button>
                      </li>
                    );
                  })}
                </ol>
                </div>

                {step ? (
                  <div className="stack">
                    <div className="row spread">
                      <h2>
                        Step {step.step}: {describe(step)}
                      </h2>
                      <div className="row">
                        <button className="button" disabled={index === 0} onClick={() => move(-1)}>
                          Previous
                        </button>
                        <button className="button" disabled={index === events.length - 1} onClick={() => move(1)}>
                          Next
                        </button>
                      </div>
                    </div>
                    <div className="shots">
                      <figure>
                        <figcaption>{step.action === "arrived" ? "Final screen" : "Before the action (what the participant saw)"}</figcaption>
                        <Screenshot src={step.screenshot_url && asset(step.screenshot_url)} alt={`Screen before step ${step.step}`} />
                      </figure>
                      {step.action !== "arrived" && (
                        <figure>
                          <figcaption>After the action</figcaption>
                          <Screenshot
                            src={step.screenshot_after_url && asset(step.screenshot_after_url)}
                            alt={`Screen after step ${step.step}`}
                          />
                        </figure>
                      )}
                    </div>

                    <div className="grid">
                    <Card title="Recorded facts">
                      <dl className="facts">
                        <dt>Page</dt>
                        <dd>
                          {path(step.url)}
                          {step.url_after && step.url_after !== step.url && ` → ${path(step.url_after)}`}
                        </dd>
                        <dt>Result</dt>
                        <dd>{step.result ?? "-"}</dd>
                        <dt>Duration</dt>
                        <dd>{step.ms === undefined ? "unavailable" : `${step.ms} ms`}</dd>
                        <Row label="Typed value" value={step.value} />
                        <Row label="New error messages" value={step.new_errors?.join(" | ")} />
                        <Row
                          label="Keyboard focus"
                          value={step.focus ? (step.focus.visible ? "visible" : "no visible indicator") : undefined}
                        />
                        <Row
                          label="Reached by keyboard"
                          value={
                            step.keyboard === "unreachable"
                              ? `no (${step.tab_presses} Tab presses; ${step.result?.replace(/^failed: /, "")})`
                              : step.tab_presses !== undefined
                                ? `yes, with ${step.tab_presses} Tab presses`
                                : undefined
                          }
                        />
                        <Row label="Mouse-only control" value={step.mouse_only_control ? "yes: not a link, button or tab stop" : undefined} />
                        <Row label="Left the tested site" value={step.left_site} />
                      </dl>
                    </Card>

                    {step.a11y && (
                      <Card title="Accessibility checks on this page" aside={<Tag>Recorded by tools, not the model</Tag>}>
                        {step.a11y.axe && (
                          <>
                            <p className="muted small">Automated rules (axe), most serious first:</p>
                            {step.a11y.axe.length === 0 ? (
                              <p>No violations found.</p>
                            ) : (
                              <ul className="list">
                                {step.a11y.axe.map((rule) => (
                                  <li key={rule}>
                                    <code>{rule}</code>
                                  </li>
                                ))}
                              </ul>
                            )}
                          </>
                        )}
                        {step.a11y.tab_walk && (
                          <dl className="facts">
                            <dt>Tab stops reached</dt>
                            <dd>
                              {step.a11y.tab_walk.tab_stops_reached} of {step.a11y.tab_walk.controls_listed} listed controls
                            </dd>
                            <Row label="No visible focus indicator" value={step.a11y.tab_walk.no_visible_focus_indicator.join(", ")} />
                            <Row label="Not reachable with Tab" value={step.a11y.tab_walk.not_reachable_by_tab.join(", ")} />
                            <Row label="Keyboard trap" value={step.a11y.tab_walk.keyboard_trap ? "yes: focus stopped moving" : undefined} />
                          </dl>
                        )}
                      </Card>
                    )}

                    {(step.reason || step.friction_note) && (
                      <Card title="Rationale recorded during the run" aside={<Tag>LLM statement, not evidence</Tag>}>
                        <dl className="facts">
                          <Row label="Reason" value={step.reason} />
                          <Row label="Expected" value={step.expected_result} />
                          <Row label="Friction note" value={step.friction_note} />
                          <Row label="Clarity (1-5)" value={step.clarity ?? undefined} />
                          <Row label="Model" value={step.llm?.model} />
                          <Row label="History patterns used" value={step.llm?.history_patterns} />
                        </dl>
                      </Card>
                    )}
                    </div>

                    <StepNetwork runId={runId!} persona={person.persona} step={step as Extra} />

                    {findingsAt(person.persona, step.step).length > 0 && (
                      <Card title="Findings that cite this step">
                        <ul className="list">
                          {findingsAt(person.persona, step.step).map((f) => (
                            <li key={f.id}>
                              <Badge value={f.priority_band} />
                              <Link to={`/runs/${runId}/findings?finding=${f.id}`}>{f.title}</Link>
                            </li>
                          ))}
                        </ul>
                      </Card>
                    )}
                  </div>
                ) : (
                  <Empty>No steps recorded for this participant yet.</Empty>
                )}
              </div>
            </>
          )
        }
      </Load>
    </Page>
  );
}

function ParticipantEvidence({ person }: { person: PersonaExtra }) {
  const errors = person.console?.filter((c) => c.level !== "warning") ?? [];
  if (!person.ground_truth && !errors.length && !person.blocked_requests?.length) return null;
  return (
    <div className="note">
      {person.ground_truth && (
        <p>
          Server records: the demo backend created <strong>{person.ground_truth.orders}</strong> order(s) for this participant.
        </p>
      )}
      {errors.length > 0 && (
        <details>
          <summary>{errors.length} browser console error(s)</summary>
          <ul className="list">
            {errors.map((c, i) => (
              <li key={i}>
                <span className="muted small">step {c.step}</span> <code>{c.text}</code>
              </li>
            ))}
          </ul>
        </details>
      )}
      {person.blocked_requests?.length > 0 && <p>Blocked by the address safety check: {person.blocked_requests.join("; ")}</p>}
    </div>
  );
}

function Row({ label, value }: { label: string; value: ReactNode }) {
  if (value === undefined || value === null || value === "") return null;
  return (
    <>
      <dt>{label}</dt>
      <dd>{value}</dd>
    </>
  );
}
