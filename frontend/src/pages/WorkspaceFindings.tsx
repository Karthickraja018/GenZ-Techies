import { useState } from "react";
import { Link } from "react-router";
import { useApi, useNames } from "../hooks";
import type { Band, Project, ReviewStatus } from "../types";
import { Badge, Empty, Load, Page, Pagination, Stat, Table, Tag, usePaging, when } from "../ui";

interface Row {
  id: string;
  title: string;
  page: string;
  category: string;
  priority: number;
  priority_band: Band;
  review_status: ReviewStatus;
  personas: string[];
  run_id: string;
  version: string;
  journey: string;
  created_at: number;
  known_issue: { id: string; title: string; status: string } | null;
}

export default function WorkspaceFindings() {
  const [project, setProject] = useState("");
  const [status, setStatus] = useState("");
  const [band, setBand] = useState("");
  const projects = useApi<Project[]>("/api/projects");
  const query = new URLSearchParams({ ...(project ? { project_id: project } : {}), ...(status ? { status } : {}), ...(band ? { band } : {}) });
  const rows = useApi<Row[]>(`/api/findings?${query}`);
  const name = useNames();
  const paging = usePaging(rows.data ?? [], 25, `${project}|${status}|${band}`);
  return (
    <Page title="All findings" intro="Findings from the 25 newest finished runs in this workspace.">
      {rows.data && (
        <div className="stats">
          {(["critical", "high", "medium", "low"] as const).map((b) => (
            <Stat key={b} label={`${b[0].toUpperCase()}${b.slice(1)} priority`} value={rows.data!.filter((f) => f.priority_band === b).length} />
          ))}
        </div>
      )}
      <div className="filters">
        <label>
          Project{" "}
          <select value={project} onChange={(e) => setProject(e.target.value)}>
            <option value="">All</option>
            {projects.data?.map((p) => (
              <option key={p.id} value={p.id}>
                {p.name}
              </option>
            ))}
          </select>
        </label>
        <label>
          Review{" "}
          <select value={status} onChange={(e) => setStatus(e.target.value)}>
            <option value="">All</option>
            <option>pending</option>
            <option>accepted</option>
            <option>rejected</option>
          </select>
        </label>
        <label>
          Priority{" "}
          <select value={band} onChange={(e) => setBand(e.target.value)}>
            <option value="">All</option>
            <option>critical</option>
            <option>high</option>
            <option>medium</option>
            <option>low</option>
          </select>
        </label>
      </div>
      <Load from={rows}>
        {(list) =>
          list.length === 0 ? (
            <Empty title="No findings match">Change the project, review state or priority above.</Empty>
          ) : (
            <>
              <p role="status">{list.length} findings.</p>
              <div className="panel">
              <Table label="Findings" head={["Finding", "Priority", "Review", "Run", "Known issue"]}>
                {paging.items.map((f) => (
                  <tr key={`${f.run_id}/${f.id}`}>
                    <td>
                      <Link to={`/runs/${f.run_id}/findings?finding=${f.id}`}>{f.title}</Link>
                      <div className="muted small">
                        <Tag>{f.category}</Tag> {f.personas.map(name).join(", ")}
                      </div>
                    </td>
                    <td>
                      <Badge value={f.priority_band} label={`${f.priority_band} ${f.priority}`} />
                    </td>
                    <td>
                      <Badge value={f.review_status} />
                    </td>
                    <td>
                      <Link to={`/runs/${f.run_id}`}>
                        {f.journey} {f.version}
                      </Link>
                      <div className="muted small">{when(f.created_at)}</div>
                    </td>
                    <td>{f.known_issue ? <Link to={`/knowledge/${f.known_issue.id}`}>{f.known_issue.status}</Link> : "-"}</td>
                  </tr>
                ))}
              </Table>
              <Pagination paging={paging} label="Findings pages" />
              </div>
            </>
          )
        }
      </Load>
    </Page>
  );
}
