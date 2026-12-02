import { Link, useSearchParams } from "react-router";
import { useApi } from "../hooks";
import { Icon } from "../icons";
import type { Band, Dashboard as Data, Outcome, Project } from "../types";
import { Badge, Bars, Card, Empty, iconOf, isActive, Load, Meter, Page, percent, Stat, Table, Tag, toneOf, when, words } from "../ui";

const OUTCOMES: Outcome[] = ["completed", "abandoned", "blocked", "error"];
const BAND_RANK: Record<Band, number> = { critical: 0, high: 1, medium: 2, low: 3 };

/**
 * Journey completion as the backend defines it (see /api/analytics): completed persona runs divided by persona
 * runs that did not end in our own error. Persona runs still in progress have no outcome yet and are not counted.
 */
function completion(outcomes: Record<Outcome, number>) {
  const eligible = outcomes.completed + outcomes.abandoned + outcomes.blocked;
  return { eligible, rate: eligible ? outcomes.completed / eligible : null };
}

export default function Dashboard() {
  const [params, setParams] = useSearchParams();
  const project = params.get("project") ?? "";
  const board = useApi<Data>(`/api/dashboard${project ? `?project_id=${project}` : ""}`, (d) =>
    !!d && d.recent_runs.some((r) => isActive(r.status)),
  );
  const projects = useApi<Project[]>("/api/projects");

  return (
    <Page
      title="Dashboard"
      intro="Synthetic test activity, findings and the work waiting for a reviewer."
      actions={
        <>
          <label className="inline-filter">
            <span>Project</span>
            <select value={project} onChange={(e) => setParams(e.target.value ? { project: e.target.value } : {})}>
              <option value="">All projects</option>
              {projects.data?.map((p) => (
                <option key={p.id} value={p.id}>
                  {p.name}
                </option>
              ))}
            </select>
          </label>
          <Link className="button ghost" to="/projects/new">
            Create project
          </Link>
          <Link className="button ghost" to="/twins/new">
            Create twin
          </Link>
          <Link className="button primary" to={`/runs/new${project ? `?project=${project}` : ""}`}>
            Start test run
          </Link>
        </>
      }
    >
      <Load from={board}>
        {(d) => {
          const { eligible, rate } = completion(d.runs.persona_outcomes);
          const outcomeTotal = OUTCOMES.reduce((n, o) => n + d.runs.persona_outcomes[o], 0);
          const byStatus = d.runs.by_status;
          // most serious first; the server already orders by priority within a band
          const toReview = [...d.pending_findings].sort((a, b) => BAND_RANK[a.priority_band] - BAND_RANK[b.priority_band]);
          return (
            <>
              {d.runs.total === 0 && (
                <Card title="Run your first test">
                  <p>
                    New here? <Link className="button primary" to="/start">Quick start</Link>{" "}
                    <span className="muted">Give a website address, describe a task in plain words and pick testers. We set up the rest.</span>
                  </p>
                  <p className="muted small">Or set each part up yourself:</p>
                  <ol className="steps">
                    <li>
                      <strong>Group the work</strong>
                      <span className="muted">A project keeps the runs, notes and known issues for one client or product.</span>
                      <Link to="/projects/new">Set up a project</Link>
                    </li>
                    <li>
                      <strong>Choose what to test</strong>
                      <span className="muted">Use the built-in demo shop, or register your own application and describe a journey.</span>
                      <Link to="/applications/new">Register an application</Link>
                    </li>
                    <li>
                      <strong>Add an AI key</strong>
                      <span className="muted">A model chooses each participant's actions and writes the findings.</span>
                      <Link to="/ai-providers">Manage AI providers</Link>
                    </li>
                    <li>
                      <strong>Send participants through</strong>
                      <span className="muted">Pick at least three, watch their replay, then accept or reject what was found.</span>
                      <Link to="/runs/new">Set up a run</Link>
                    </li>
                  </ol>
                </Card>
              )}
              {d.warnings.map((w) => (
                <p className="note warn" key={w}>
                  {w}
                </p>
              ))}

              <div className="stats kpis">
                <Stat label="Active projects" value={d.projects?.active ?? "n/a"} to="/projects" />
                <Stat label="Digital twins" value={d.twins ?? "n/a"} to="/twins" />
                <Stat
                  label="Test runs"
                  value={d.runs.total}
                  to="/runs"
                  hint={`${byStatus.queued} queued, ${byStatus.running + byStatus.analyzing} running, ${byStatus.failed} failed`}
                />
                <Stat
                  label="Journey completion"
                  value={percent(rate)}
                  to="/analytics"
                  hint={rate === null ? "No finished persona runs yet" : `${d.runs.persona_outcomes.completed} of ${eligible} persona runs, tool errors excluded`}
                />
                <Stat label="Findings waiting for review" value={d.findings.by_review.pending} hint={`of ${d.findings.total} findings`} />
                <Stat label="Observations waiting for review" value={d.pending_observations?.total ?? "n/a"} />
              </div>

              <div className="grid">
                <Card title="Persona outcomes" aside={<span className="muted small">{d.runs.total} runs</span>}>
                  {outcomeTotal === 0 ? (
                    <Empty>No persona has finished a journey yet.</Empty>
                  ) : (
                    <>
                      <div className="outcome-head">
                        <span className="outcome-rate num">{percent(rate)}</span>
                        <span className="muted small">
                          journey completion: {d.runs.persona_outcomes.completed} of {eligible} persona runs
                        </span>
                      </div>
                      <Meter values={d.runs.persona_outcomes} legend={false} large />
                      <ul className="breakdown" aria-label="Persona outcomes">
                        {OUTCOMES.map((o) => (
                          <li key={o} className={`t-${toneOf(o)}`}>
                            <span className="label">
                              <Icon name={iconOf(o)} />
                              <span className="cap">{o}</span>
                              {o === "error" && <span className="muted xsmall">tool or LLM failure</span>}
                            </span>
                            <span className="num">{d.runs.persona_outcomes[o]}</span>
                            <span className="num pct">{Math.round((d.runs.persona_outcomes[o] / outcomeTotal) * 100)}%</span>
                          </li>
                        ))}
                      </ul>
                      <p className="muted xsmall">
                        "Error" is a failure of the tool or the LLM. It is not persona abandonment, so it is left out of the completion rate.
                      </p>
                    </>
                  )}
                </Card>

                <Card title="Findings" aside={<span className="muted small">{d.findings.total} in total</span>}>
                  {d.findings.total === 0 ? (
                    <Empty>No findings yet. They appear when a run has been analysed.</Empty>
                  ) : (
                    <>
                      <Bars title="By priority" values={d.findings.by_band} toned />
                      <Bars title="Review status" values={d.findings.by_review} toned />
                      <p className="muted xsmall">{d.scope}</p>
                    </>
                  )}
                </Card>
              </div>

                <Card title="Recent runs" aside={<Link to="/runs">All runs</Link>}>
                  {d.recent_runs.length === 0 ? (
                    <Empty title="No runs yet">
                      <Link to="/runs/new">Start the first one.</Link>
                    </Empty>
                  ) : (
                    <Table
                      label="Recent runs"
                      head={["Run", "Project", "Status", "Persona outcomes", "Findings", "Started", <span key="a" className="visually-hidden">Actions</span>]}
                    >
                      {d.recent_runs.map((r) => (
                        <tr key={r.run_id}>
                          <td>
                            <Link to={`/runs/${r.run_id}`}>
                              {r.journey_name ?? words(r.journey)} {r.version}
                            </Link>
                          </td>
                          <td>{r.project_name ?? <span className="muted">-</span>}</td>
                          <td>
                            <Badge value={r.status} />
                          </td>
                          <td>
                            <div className="mini">
                              <Meter values={r.outcomes} legend={false} />
                            </div>
                            <span className="muted xsmall">
                              {Object.entries(r.outcomes)
                                .filter(([, n]) => n > 0)
                                .map(([o, n]) => `${n} ${o}`)
                                .join(", ") || "-"}
                            </span>
                          </td>
                          <td className="num">{r.finding_count ?? "-"}</td>
                          <td className="nowrap muted small">{when(r.created_at)}</td>
                          <td className="actions">
                            <span className="row-actions">
                              <Link to={`/runs/${r.run_id}/replay`}>Replay</Link>
                              {r.status === "done" && <Link to={`/runs/${r.run_id}/findings`}>Findings</Link>}
                            </span>
                          </td>
                        </tr>
                      ))}
                    </Table>
                  )}
                </Card>

              <div className="split">
                <div className="stack">
                  <Card title="Findings to review" aside={toReview.length > 0 && <span className="muted small">{toReview.length} shown</span>}>
                    {toReview.length === 0 && <Empty>Nothing is waiting.</Empty>}
                    <ul className="review-list">
                      {toReview.map((f) => (
                        <li key={`${f.run_id}/${f.id}`} className={`review-item${f.priority_band === "critical" ? " is-critical" : ""}`}>
                          <Badge value={f.priority_band} />
                          <div className="review-body">
                            <Link to={`/runs/${f.run_id}/findings?finding=${f.id}`}>{f.title}</Link>
                            <span className="muted xsmall">
                              {f.page} in run <span className="mono">{f.run_id}</span>
                            </span>
                          </div>
                          <Badge value="pending" />
                        </li>
                      ))}
                    </ul>
                  </Card>

                  <Card title="Recent activity">
                    {d.activity.length === 0 && <Empty>No activity yet.</Empty>}
                    <ul className="list">
                      {d.activity.map((a, i) => (
                        <li key={i}>
                          <span className="muted small nowrap when">{when(a.at)}</span>
                          <Link
                            to={
                              a.type === "review"
                                ? `/runs/${a.run_id}/findings?finding=${a.finding_id}`
                                : a.run_id
                                  ? `/runs/${a.run_id}`
                                  : a.twin_id
                                    ? `/twins/${a.twin_id}?tab=versions`
                                    : `/projects/${a.project_id}`
                            }
                          >
                            {a.label}
                          </Link>
                        </li>
                      ))}
                    </ul>
                  </Card>
                </div>

                <div className="stack">
                  <Card title="Behaviour observations to review">
                    {!d.pending_observations?.items.length && <Empty>Nothing is waiting. Observations come from twin runs.</Empty>}
                    <ul className="list">
                      {d.pending_observations?.items.slice(0, 5).map((o) => (
                        <li key={o.id}>
                          <Tag>{o.kind}</Tag>
                          <Link to={`/twins/${o.twin_id}?tab=observations&obs=${o.id}`}>
                            {o.twin_name}: {words(o.pattern)} on {o.page}
                          </Link>
                        </li>
                      ))}
                    </ul>
                  </Card>

                  <Card title="Accepted behaviour">
                    {d.highlights.length === 0 && <Empty>No observation has been accepted yet.</Empty>}
                    <ul className="list">
                      {d.highlights.map((o) => (
                        <li key={o.id}>
                          <Tag>{o.kind}</Tag>
                          <Link to={`/twins/${o.twin_id}?tab=observations&obs=${o.id}`}>
                            {o.twin_name}: {words(o.pattern)} on {o.page}
                          </Link>
                        </li>
                      ))}
                    </ul>
                  </Card>
                </div>
              </div>
            </>
          );
        }}
      </Load>
    </Page>
  );
}
