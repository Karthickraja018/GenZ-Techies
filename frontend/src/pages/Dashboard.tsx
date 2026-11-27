import { Link, useSearchParams } from "react-router";
import { useApi } from "../hooks";
import type { Dashboard as Data, Project } from "../types";
import { Badge, Bars, Card, Empty, isActive, Load, Page, Stat, Table, Tag, when, words } from "../ui";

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
      <div className="row filters">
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
      </div>
      <Load from={board}>
        {(d) => (
          <>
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
                <div className="row">
                  {Object.entries(d.runs.persona_outcomes).map(([outcome, n]) => (
                    <Badge key={outcome} value={outcome} label={`${n} ${outcome}`} />
                  ))}
                </div>
                <p className="muted small">"Error" is a failure of the tool or the LLM. It is not persona abandonment.</p>
              </Card>
              <Card title="Findings">
                <div className="grid tight">
                  <Bars title="By priority" values={d.findings.by_band} />
                  <Bars title="By review" values={d.findings.by_review} />
                </div>
                <p className="muted small">{d.scope}</p>
              </Card>
            </div>

            <div className="grid">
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
                  {d.pending_observations?.items.map((o) => (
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

            <Card title="Recent runs" aside={<Link to="/runs">All runs</Link>}>
              {d.recent_runs.length === 0 ? (
                <Empty>
                  No runs yet. <Link to="/runs/new">Start the first one.</Link>
                </Empty>
              ) : (
                <Table label="Recent runs" head={["Run", "Project", "Status", "Mode", "Outcomes", "Findings"]}>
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
                      <td>{r.decider === "mock" ? "Mock script" : "LLM"}</td>
                      <td>
                        {Object.entries(r.outcomes)
                          .filter(([, n]) => n > 0)
                          .map(([o, n]) => `${n} ${o}`)
                          .join(", ") || "-"}
                      </td>
                      <td className="num">{r.finding_count ?? "-"}</td>
                    </tr>
                  ))}
                </Table>
              )}
            </Card>

            <div className="grid">
              <Card title="Recent activity">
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
              <Card title="Accepted behaviour">
                {d.highlights.length === 0 && <Empty>No observation has been accepted yet.</Empty>}
                <ul className="list">
                  {d.highlights.map((o) => (
                    <li key={o.id}>
                      <Tag>{o.kind}</Tag>
                      {o.decider === "mock" && <Tag>mock run</Tag>}
                      <Link to={`/twins/${o.twin_id}?tab=observations&obs=${o.id}`}>
                        {o.twin_name}: {words(o.pattern)} on {o.page}
                      </Link>
                    </li>
                  ))}
                </ul>
              </Card>
            </div>
          </>
        )}
      </Load>
    </Page>
  );
}
