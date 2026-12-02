import { useState } from "react";
import { Link, useSearchParams } from "react-router";
import { useApi, useNames } from "../hooks";
import type { Analytics as Data, Journey, Project } from "../types";
import { Badge, Bars, Card, Empty, Load, Page, percent, Stat, Table } from "../ui";

const KEYS = ["project_id", "journey", "version", "persona"] as const;
// one hue, light to dark; the text colour flips so the count stays readable
const RAMP = ["#cce3fd", "#9dc8f7", "#6aabf1", "#2370cd", "#0f4a96"];
const shade = (rate: number) => {
  if (rate === 0) return undefined;
  const i = Math.min(RAMP.length - 1, Math.floor(rate * RAMP.length));
  return { background: RAMP[i], color: i >= 3 ? "#fff" : "#0b0b0b" };
};

export default function Analytics() {
  const [params, setParams] = useSearchParams();
  const query = new URLSearchParams(KEYS.flatMap((k) => (params.get(k) ? [[k, params.get(k)!]] : []))).toString();
  const stats = useApi<Data>(`/api/analytics?${query}`);
  const projects = useApi<Project[]>("/api/projects?include_archived=true");
  const journeys = useApi<Journey[]>("/api/journeys");
  const name = useNames();

  const filter = (key: (typeof KEYS)[number], label: string, options: [string, string][]) => (
    <label>
      {label}{" "}
      <select
        value={params.get(key) ?? ""}
        onChange={(e) => {
          const next = new URLSearchParams(params);
          if (e.target.value) next.set(key, e.target.value);
          else next.delete(key);
          setParams(next, { replace: true });
        }}
      >
        <option value="">All</option>
        {options.map(([value, text]) => (
          <option key={value} value={value}>
            {text}
          </option>
        ))}
      </select>
    </label>
  );

  return (
    <Page title="Analytics and heatmap" intro="Outcomes of simulated sessions. These are not real-user statistics.">
      <div className="filters">
        {filter("project_id", "Project", projects.data?.map((p) => [p.id, p.name]) ?? [])}
        {filter("journey", "Journey", journeys.data?.map((j) => [j.id, j.name]) ?? [])}
        {filter("version", "Version", [...new Set([...(stats.data?.versions ?? []), ...(params.get("version") ? [params.get("version")!] : [])])].map((v) => [v, v]))}
        {filter("persona", "Participant", stats.data?.personas.map((p) => [p, name(p)]) ?? [])}
      </div>
      <Load from={stats}>
        {(d) =>
          d.persona_runs === 0 ? (
            <Empty>No finished runs match these filters.</Empty>
          ) : (
            <>
              <p className="note warn">{d.note}</p>
              <div className="stats">
                <Stat
                  label="Journey completion"
                  value={percent(d.completion_rate)}
                  hint={`${d.outcomes.completed} of ${d.eligible} eligible persona runs`}
                />
                <Stat label="Abandoned" value={d.outcomes.abandoned} />
                <Stat label="Blocked" value={d.outcomes.blocked} />
                <Stat label="Tool errors (excluded)" value={d.outcomes.error} />
              </div>
              <p className="muted small">Completion rate: {d.definitions.completion_rate}.</p>

              <Card title="Participant comparison">
                <Table
                  label="Participant comparison"
                  head={["Participant", "Runs", "Completed", "Abandoned", "Blocked", "Errors", "Completion", "Avg steps*", "Avg time*"]}
                >
                  {d.by_persona.map((p) => (
                    <tr key={p.persona}>
                      <td>{name(p.persona)}</td>
                      <td className="num">{p.runs}</td>
                      <td className="num">{p.completed}</td>
                      <td className="num">{p.abandoned}</td>
                      <td className="num">{p.blocked}</td>
                      <td className="num">{p.error}</td>
                      <td className="num">{percent(p.completion_rate)}</td>
                      <td className="num">{p.avg_steps_completed ?? "n/a"}</td>
                      <td className="num">{p.avg_duration_s_completed === null ? "n/a" : `${p.avg_duration_s_completed} s`}</td>
                    </tr>
                  ))}
                </Table>
                <p className="muted small">* Completed sessions only. Mixing journeys or modes makes averages hard to compare.</p>
              </Card>

              <h2>Abandonment heatmap</h2>
              <p className="muted">Each cell counts {d.definitions.heatmap}. Select a coloured cell to open those runs.</p>
              {d.heatmaps.map((h) => (
                <Heatmap key={h.journey} map={h} />
              ))}

              <Card title="Finding distribution" className="fill">
                <div className="grid tight">
                  <Bars title="By priority" values={d.findings.by_band} />
                  <Bars title="By category" values={d.findings.by_category} />
                  <Bars title="By review" values={d.findings.by_review} />
                </div>
                <p className="muted small">
                  {d.findings.total} findings from the {d.findings.runs_counted} newest matching run(s).
                </p>
              </Card>
            </>
          )
        }
      </Load>
    </Page>
  );
}

function Heatmap({ map }: { map: Data["heatmaps"][number] }) {
  const name = useNames();
  const [open, setOpen] = useState<string>();
  const selected = map.pages.find((p) => p.page === open);
  return (
    <Card
      title={map.name}
      aside={
        <span className="muted small">
          {map.stopped} of {map.eligible_persona_runs} eligible persona runs stopped
        </span>
      }
    >
      {map.pages.length === 0 ? (
        <Empty>No eligible sessions, so there is nothing to show.</Empty>
      ) : (
        <>
          <div className="heat">
            {map.pages.map((p) => (
              <button
                key={p.page}
                style={shade(p.rate)}
                aria-expanded={open === p.page}
                disabled={p.stopped === 0}
                title={`${p.page}: ${p.stopped} stopped of ${p.reached} that reached it`}
                onClick={() => setOpen(open === p.page ? undefined : p.page)}
              >
                <span>{p.page}</span>
                <strong>{percent(p.rate)}</strong>
                <span className="small">
                  {p.stopped} of {p.reached} stopped
                </span>
              </button>
            ))}
          </div>
          <p className="legend small">
            Share stopped: <span className="swatch none" /> 0%
            {RAMP.map((c, i) => (
              <span key={c}>
                <span className="swatch" style={{ background: c }} /> {i === 0 ? ">0" : i * 20}-{(i + 1) * 20}%
              </span>
            ))}
          </p>
          {selected && (
            <ul className="list">
              {selected.contributors.map((c, i) => (
                <li key={i}>
                  <Badge value={c.outcome} />
                  <Link to={`/runs/${c.run_id}/replay?persona=${c.persona}&step=${c.step}`}>
                    {name(c.persona)}, step {c.step} of {c.run_id}
                  </Link>
                  <span className="muted small">{c.reason}</span>
                </li>
              ))}
            </ul>
          )}
        </>
      )}
    </Card>
  );
}
