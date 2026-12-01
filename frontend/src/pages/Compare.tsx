import { Link, useSearchParams } from "react-router";
import { useApi, useNames } from "../hooks";
import type { BriefFinding, CompareSide, Comparison, RunListItem } from "../types";
import { Badge, Card, Empty, Load, Page, percent, Table, when, words } from "../ui";

const METRICS = ["interaction_count", "retry_frequency", "repeated_action_ratio", "exploration_ratio", "recovery_rate", "task_efficiency"];

export default function Compare() {
  const [params, setParams] = useSearchParams();
  const a = params.get("a") ?? "";
  const b = params.get("b") ?? "";
  const runs = useApi<RunListItem[]>("/api/runs");
  const name = useNames();
  const result = useApi<Comparison>(a && b && a !== b ? `/api/runs/${a}/compare/${b}` : null);
  const done = runs.data?.filter((r) => r.status === "done") ?? [];

  const pick = (key: "a" | "b", label: string, value: string) => (
    <label>
      {label}{" "}
      <select
        value={value}
        onChange={(e) => {
          const next = new URLSearchParams(params);
          next.set(key, e.target.value);
          setParams(next, { replace: true });
        }}
      >
        <option value="">Choose a finished run</option>
        {done.map((r) => (
          <option key={r.run_id} value={r.run_id}>
            {r.request.journey} {r.request.version}, {when(r.created_at)} ({r.run_id.slice(-4)})
          </option>
        ))}
      </select>
    </label>
  );

  return (
    <Page title="Compare runs" intro="Before and after: use the same journey, participants and mode, and change only the version.">
      <Load from={runs}>
        {() => (
          <div className="filters">
            {pick("a", "A (before)", a)}
            {pick("b", "B (after)", b)}
          </div>
        )}
      </Load>
      {(!a || !b) && (
        <Empty>
          Choose two finished runs. A is the earlier version, B the later one: you will see each participant's outcome and behaviour side by
          side, and which findings appear in only one of them.
        </Empty>
      )}
      {a && a === b && <Empty>Choose two different runs.</Empty>}
      <Load from={result}>
        {(c) => (
          <>
            {!c.comparable && (
              <div className="note warn">
                <strong>Test conditions differ:</strong>
                <ul>
                  {c.warnings.map((w) => (
                    <li key={w}>{w}</li>
                  ))}
                </ul>
                A version difference is expected in a before/after comparison. Any other difference makes the results unreliable.
              </div>
            )}
            <p className="muted">{c.note}</p>
            <Card title="Participants" aside={<span className="small"><Link to={`/runs/${c.run_a}`}>Run A</Link> | <Link to={`/runs/${c.run_b}`}>Run B</Link></span>}>
              {c.twins.length === 0 && <Empty>The runs share no participants.</Empty>}
              <div className="grid wide">
              {c.twins.map((t) => (
                <div key={t.persona}>
                  <h3>{name(t.persona)}</h3>
                  <Table label={`Comparison for ${name(t.persona)}`} head={["Measure", "A", "B", "B minus A"]}>
                    <tr>
                      <td>Outcome</td>
                      <td>
                        <Badge value={t.a.outcome} />
                      </td>
                      <td>
                        <Badge value={t.b.outcome} />
                      </td>
                      <td />
                    </tr>
                    {t.a.metrics || t.b.metrics ? (
                      METRICS.map((m) => (
                        <tr key={m}>
                          <td>{words(m)}</td>
                          <td className="num">{value(t.a, m)}</td>
                          <td className="num">{value(t.b, m)}</td>
                          <td className="num">{change(t.delta[m], m)}</td>
                        </tr>
                      ))
                    ) : (
                      <tr>
                        <td colSpan={4} className="muted">
                          Behaviour metrics are recorded for digital twin runs only.
                        </td>
                      </tr>
                    )}
                  </Table>
                </div>
              ))}
              </div>
            </Card>
            {c.findings ? (
              <>
                <p>{c.findings.in_both} findings appear in both runs.</p>
                <div className="grid fill">
                  <FindingList title="Only in A (not seen in B)" items={c.findings.only_in_a} />
                  <FindingList title="Only in B (new in B)" items={c.findings.only_in_b} />
                </div>
                <p className="muted small">
                  "Not seen" is not the same as verified fixed: confirm in replay. The model decides whether a finding is the same problem as an earlier one.
                </p>
              </>
            ) : (
              <Empty>One of the runs has no findings report.</Empty>
            )}
          </>
        )}
      </Load>
    </Page>
  );
}

function value(side: CompareSide, metric: string) {
  const v = side.metrics?.[metric] as number | null | undefined;
  if (v === null || v === undefined) return "n/a";
  return metric === "interaction_count" ? v : percent(v);
}

function change(delta: number | null | undefined, metric: string) {
  if (delta === null || delta === undefined) return "n/a";
  const shown = metric === "interaction_count" ? delta : `${Math.round(delta * 100)} pts`;
  return delta > 0 ? `+${shown}` : shown;
}

function FindingList({ title, items }: { title: string; items: BriefFinding[] }) {
  return (
    <Card title={`${title}: ${items.length}`}>
      {items.length === 0 && <Empty>None.</Empty>}
      <ul className="list">
        {items.map((f, i) => (
          <li key={i}>
            <Badge value={f.severity} />
            <span>{f.title}</span>
          </li>
        ))}
      </ul>
    </Card>
  );
}
