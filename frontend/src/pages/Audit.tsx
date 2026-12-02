import { useState } from "react";
import { useApi } from "../hooks";
import type { AuditEvent } from "../types";
import { Empty, Load, Page, Table, when } from "../ui";

export default function Audit() {
  const log = useApi<AuditEvent[]>("/api/audit?limit=300");
  const [filter, setFilter] = useState("");
  return (
    <Page title="Activity log" intro="Who did what in this workspace. Passwords, tokens and keys are never recorded.">
      <div className="filters">
        <label className="grow">
          Filter <input type="search" placeholder="Person, action, record or detail" value={filter} onChange={(e) => setFilter(e.target.value)} />
        </label>
      </div>
      <Load from={log}>
        {(rows) => {
          const shown = rows.filter((r) => `${r.actor.name} ${r.action} ${r.resource} ${r.detail}`.toLowerCase().includes(filter.toLowerCase()));
          return shown.length === 0 ? (
            <Empty title="No activity recorded">Actions in this workspace appear here as they happen.</Empty>
          ) : (
            <div className="panel">
            <Table label="Activity" head={["When", "Who", "Action", "Record", "Detail"]}>
              {shown.map((r) => (
                <tr key={r.id}>
                  <td className="nowrap">{when(r.created_at)}</td>
                  <td>{r.actor.name}</td>
                  <td>{r.action}</td>
                  <td>
                    <code>{r.resource}</code>
                  </td>
                  <td>{r.detail}</td>
                </tr>
              ))}
            </Table>
            </div>
          );
        }}
      </Load>
    </Page>
  );
}
