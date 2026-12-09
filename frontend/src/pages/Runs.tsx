import { useState } from "react";
import { Link } from "react-router";
import { useApi, useNames } from "../hooks";
import type { RunListItem } from "../types";
import { Badge, Card, Empty, isActive, Load, Page, Pagination, Stat, Table, Tag, Trace, usePaging, when, words } from "../ui";

export function RunTable({ runs }: { runs: RunListItem[] }) {
  const name = useNames();
  return (
    <Table label="Test runs" head={["Run", "Status", "Type", "Participants", "Completed", "Findings", <span key="a" className="visually-hidden">Open</span>]}>
      {runs.map((r) => (
        <tr key={r.run_id}>
          <td>
            <Link to={`/runs/${r.run_id}`}>
              {r.request.journey_snapshot?.name ?? words(r.request.journey)} {r.request.version}
            </Link>
            <div className="muted small">{when(r.created_at)}</div>
          </td>
          <td>
            <Badge value={r.status} />
          </td>
          <td>
            {r.request.twins ? <Tag>twins</Tag> : "personas"}
          </td>
          <td>{r.request.personas.map((p) => r.request.twin_snapshots?.[p]?.persona.name ?? name(p)).join(", ")}</td>
          <td className="num">
            {r.summary.length > 0 && (
              <span className="mini">
                {r.summary.map((s) => (
                  <Trace key={s.persona} steps={s.steps} max={Math.max(...r.summary.map((x) => x.steps))} outcome={s.outcome} />
                ))}
              </span>
            )}
            {r.status === "done" ? `${r.completed} of ${r.request.personas.length}` : "-"}
          </td>
          <td className="num">{r.findings ?? "-"}</td>
          <td className="actions">
            <span className="row-actions">
              <Link to={`/runs/${r.run_id}/replay`}>Replay</Link>
              {r.status === "done" && <Link to={`/runs/${r.run_id}/findings`}>Findings</Link>}
              {!isActive(r.status) && <Link to={`/runs/${r.run_id}?rerun=1`}>Rerun</Link>}
            </span>
          </td>
        </tr>
      ))}
    </Table>
  );
}

/** The newest runs, for screens whose own list is short: the way back to results from there. */
export function LatestRuns({ title = "Latest runs", only }: { title?: string; only?: (run: RunListItem) => boolean }) {
  const runs = useApi<RunListItem[]>("/api/runs", (r) => !!r?.some((x) => isActive(x.status)));
  return (
    <Card title={title} aside={<Link to="/runs">All runs</Link>}>
      <Load from={runs} rows={2}>
        {(rows) => {
          const shown = (only ? rows.filter(only) : rows).slice(0, 8);
          return shown.length === 0 ? (
            <Empty title="No runs to show yet">
              <Link to="/runs/new">Set up a run</Link> and its results appear here.
            </Empty>
          ) : (
            <RunTable runs={shown} />
          );
        }}
      </Load>
    </Card>
  );
}

export default function Runs() {
  const runs = useApi<RunListItem[]>("/api/runs", (r) => !!r?.some((x) => isActive(x.status)));
  const [status, setStatus] = useState("");
  const [search, setSearch] = useState("");
  const name = useNames();
  const all = runs.data ?? [];
  const shown = all.filter(
    (r) =>
      (!status || (status === "active" ? isActive(r.status) : r.status === status)) &&
      `${r.run_id} ${r.request.journey_snapshot?.name ?? words(r.request.journey)} ${r.request.version} ${r.request.personas.map(name).join(" ")}`
        .toLowerCase()
        .includes(search.toLowerCase()),
  );
  const paging = usePaging(shown, 20, `${status}|${search}`);
  return (
    <Page
      title="Runs and reports"
      intro="The 50 newest runs."
      actions={
        <Link className="button primary" to="/runs/new">
          Start test run
        </Link>
      }
    >
      {runs.data && (
        <div className="stats">
          <Stat label="Runs listed" value={all.length} />
          <Stat label="In progress" value={all.filter((r) => isActive(r.status)).length} />
          <Stat label="Finished" value={all.filter((r) => r.status === "done").length} />
          <Stat label="Failed" value={all.filter((r) => r.status === "failed").length} />
        </div>
      )}
      <div className="filters">
        <label className="grow">
          Search <input type="search" placeholder="Journey, version or participant" value={search} onChange={(e) => setSearch(e.target.value)} />
        </label>
        <label>
          Status{" "}
          <select value={status} onChange={(e) => setStatus(e.target.value)}>
            <option value="">All</option>
            <option value="active">In progress</option>
            <option value="done">Finished</option>
            <option value="failed">Failed</option>
            <option value="cancelled">Cancelled</option>
          </select>
        </label>
      </div>
      <Load from={runs}>
        {(rows) =>
          rows.length === 0 ? (
            <Empty title="No runs yet">
              <Link to="/runs/new">Set up the first run.</Link>
            </Empty>
          ) : shown.length === 0 ? (
            <Empty title="No run matches">Change the search or the status above.</Empty>
          ) : (
            <div className="panel">
              <RunTable runs={paging.items} />
              <Pagination paging={paging} label="Runs pages" />
            </div>
          )
        }
      </Load>
    </Page>
  );
}
