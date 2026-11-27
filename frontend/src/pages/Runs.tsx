import { Link } from "react-router";
import { useApi, useNames } from "../hooks";
import type { RunListItem } from "../types";
import { Badge, Empty, isActive, Load, Page, Table, Tag, when, words } from "../ui";

export function RunTable({ runs }: { runs: RunListItem[] }) {
  const name = useNames();
  return (
    <Table label="Test runs" head={["Run", "Status", "Mode", "Participants", "Completed", "Findings", "Open"]}>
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
            {r.request.decider === "mock" ? "Mock script" : "LLM"} {r.request.twins && <Tag>twins</Tag>}
          </td>
          <td>{r.request.personas.map((p) => r.request.twin_snapshots?.[p]?.persona.name ?? name(p)).join(", ")}</td>
          <td className="num">{r.status === "done" ? `${r.completed} of ${r.request.personas.length}` : "-"}</td>
          <td className="num">{r.findings ?? "-"}</td>
          <td className="nowrap">
            <Link to={`/runs/${r.run_id}/replay`}>Replay</Link>
            {r.status === "done" && (
              <>
                {" | "}
                <Link to={`/runs/${r.run_id}/findings`}>Findings</Link>
              </>
            )}
          </td>
        </tr>
      ))}
    </Table>
  );
}

export default function Runs() {
  const runs = useApi<RunListItem[]>("/api/runs", (r) => !!r?.some((x) => isActive(x.status)));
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
      <Load from={runs}>
        {(rows) => (rows.length === 0 ? <Empty>No runs yet.</Empty> : <RunTable runs={rows} />)}
      </Load>
    </Page>
  );
}
