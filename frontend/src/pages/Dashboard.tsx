import { Link, useSearchParams } from "react-router";
import { useApi } from "../hooks";
import type { Dashboard as Data, Project } from "../types";
import { Badge, Bars, Card, Empty, isActive, Load, Meter, Page, Stat, Table, Tag, when, words } from "../ui";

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
          <Link className="button" to="/projects">
            Create project
          </Link>
          <Link className="button" to="/twins/new">
            Create twin
          </Link>
          <Link className="button primary" to={`/runs/new${project ? `?project=${project}` : ""}`}>
            Start test run
          </Link>
        </>
      }
    >
      <div className="filters">
        <label>
          Project{" "}
          <select value={project} onChange={(e) => setParams(e.target.value ? { project: e.target.value } : {})}>
            <option value="">All projects</option>
            {projects.data?.map((p) => (
              <option key={p.id} value={p.id}>
                {p.name}
              </option>
            ))}
          </select>
        </label>
        {board.data && <p className="muted small count">{board.data.scope}</p>}
      </div>
      <Load from={board}>
        {(d) => (
          <>
            {d.runs.total === 0 && (
              <Card title="Run your first test">
                <ol className="steps">
                  <li>
                    <strong>Group the work</strong>
                    <span className="muted">A project keeps the runs, notes and known issues for one client or product.</span>
                    <Link to="/projects">Set up a project</Link>
                  </li>
                  <li>
                    <strong>Choose what to test</strong>
                    <span className="muted">Use the built-in demo shop, or register your own application and describe a journey.</span>
                    <Link to="/applications">Register an application</Link>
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
            <div className="stats">
              <Stat label="Active projects" value={d.projects?.active ?? "n/a"} to="/projects" />
              <Stat label="Digital twins" value={d.twins ?? "n/a"} to="/twins" />
              <Stat
                label="Test runs"
                value={d.runs.total}
                to="/runs"
                hint={`${d.runs.by_status.queued} queued, ${d.runs.by_status.running + d.runs.by_status.analyzing} running, ${d.runs.by_status.failed} failed`}
              />
              <Stat label="Findings waiting for review" value={d.findings.by_review.pending} />
              <Stat label="Observations waiting for review" value={d.pending_observations?.total ?? "n/a"} />
            </div>

            <div className="grid">
              <Card title="Persona outcomes">
                <Meter values={d.runs.persona_outcomes} />
                <p className="muted small">"Error" is a failure of the tool or the LLM. It is not persona abandonment.</p>
              </Card>
              <Card title="Findings">
                <div className="grid tight">
                  <Bars title="By priority" values={d.findings.by_band} />
                  <Bars title="By review" values={d.findings.by_review} />
                </div>
              </Card>
            </div>

            <div className="split fill">
              <div className="stack">
              <Card title="Recent runs" aside={<Link to="/runs">All runs</Link>}>
                {d.recent_runs.length === 0 ? (
                  <Empty>
                    No runs yet. <Link to="/runs/new">Start the first one.</Link>
                  </Empty>
                ) : (
                  <Table label="Recent runs" head={["Run", "Project", "Status", "Outcomes", "Findings"]}>
                    {d.recent_runs.map((r) => (
                      <tr key={r.run_id}>
                        <td>
                          <Link to={`/runs/${r.run_id}`}>
                            {r.journey_name ?? words(r.journey)} {r.version}
                          </Link>
                          <div className="muted small">{when(r.created_at)}</div>
                        </td>
                        <td>{r.project_name ?? "-"}</td>
                        <td>
                          <Badge value={r.status} />
                        </td>
                        <td>
                          <div className="mini">
                            <Meter values={r.outcomes} legend={false} />
                          </div>
                          <span className="small">
                            {Object.entries(r.outcomes)
                              .filter(([, n]) => n > 0)
                              .map(([o, n]) => `${n} ${o}`)
                              .join(", ") || "-"}
                          </span>
                        </td>
                        <td className="num">{r.finding_count ?? "-"}</td>
                      </tr>
                    ))}
                  </Table>
                )}
              </Card>
              <Card title="Recent activity" className="fill">
                {d.activity.length === 0 && <Empty>No activity yet.</Empty>}
                <ul className="list">
                  {d.activity.map((a, i) => (
                    <li key={i}>
                      <span className="muted small nowrap">{when(a.at)}</span>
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
              <Card title="Findings to review">
                {d.pending_findings.length === 0 && <Empty>Nothing is waiting.</Empty>}
                <ul className="list">
                  {d.pending_findings.map((f) => (
                    <li key={`${f.run_id}/${f.id}`}>
                      <Badge value={f.priority_band} />
                      <Link to={`/runs/${f.run_id}/findings?finding=${f.id}`}>{f.title}</Link>
                    </li>
                  ))}
                </ul>
              </Card>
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
              <Card title="Accepted behaviour" className="fill">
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
        )}
      </Load>
    </Page>
  );
}
