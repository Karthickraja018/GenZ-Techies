import type { ReactNode } from "react";
import { Link, useSearchParams } from "react-router";
import { useApi, useNames } from "../hooks";
import type { BriefFinding, CompareSide, Comparison, RunListItem } from "../types";
import { Icon } from "../icons";
import type { Outcome } from "../types";
import { Badge, Card, Empty, Load, Page, percent, Stat, Table, when, words } from "../ui";

const METRICS = ["interaction_count", "retry_frequency", "repeated_action_ratio", "exploration_ratio", "recovery_rate", "task_efficiency"];

/**
 * Which way is better, where docs/BEHAVIOURAL_INTELLIGENCE.md defines it: fewer retries and repeats, more recovery and
 * efficiency. A raw action count and the exploration ratio have no better direction, so they are shown without a verdict.
 */
const BETTER: Record<string, "lower" | "higher"> = {
  retry_frequency: "lower",
  repeated_action_ratio: "lower",
  recovery_rate: "higher",
  task_efficiency: "higher",
};

type Verdict = "improved" | "regressed" | "unchanged" | "changed";

/** Completing the journey is the only outcome change with a clear direction; an error is the tool's, so it is not compared. */
function outcomeVerdict(a: Outcome, b: Outcome): Verdict | undefined {
  if (a === "error" || b === "error") return undefined;
  if (a === b) return "unchanged";
  if (b === "completed") return "improved";
  if (a === "completed") return "regressed";
  return "changed";
}

const VERDICT_TONE: Record<Verdict, string> = { improved: "success", regressed: "danger", unchanged: "neutral", changed: "neutral" };
const VERDICT_ICON: Record<Verdict, string> = { improved: "circle-check", regressed: "triangle-alert", unchanged: "minus", changed: "minus" };

function Verdict({ verdict, children }: { verdict: Verdict; children?: ReactNode }) {
  return (
    <span className={`delta t-${VERDICT_TONE[verdict]}`}>
      <Icon name={VERDICT_ICON[verdict]} size={14} />
      {children}
      <span>{verdict}</span>
    </span>
  );
}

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
            <div className="compare-runs">
              <div className="compare-side">
                <span className="label">Run A (before)</span>
                <Link to={`/runs/${c.run_a}`}>{runLabel(runs.data, c.run_a)}</Link>
              </div>
              <div className="compare-side">
                <span className="label">Run B (after)</span>
                <Link to={`/runs/${c.run_b}`}>{runLabel(runs.data, c.run_b)}</Link>
              </div>
            </div>
            <Summary c={c} />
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
                      <td>{(() => {
                        const v = outcomeVerdict(t.a.outcome, t.b.outcome);
                        return v ? <Verdict verdict={v} /> : <span className="muted small">not compared: tool error</span>;
                      })()}</td>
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
                <div className="grid">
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
  const text = delta > 0 ? `+${shown}` : String(shown);
  const better = BETTER[metric];
  if (!better || delta === 0) return <span className="delta">{text}{delta === 0 && better ? " unchanged" : ""}</span>;
  const verdict: Verdict = (delta > 0) === (better === "higher") ? "improved" : "regressed";
  return <Verdict verdict={verdict}>{text}</Verdict>;
}

/** What changed between the two runs, counted from the comparison itself. */
function Summary({ c }: { c: Comparison }) {
  const verdicts = c.twins.map((t) => outcomeVerdict(t.a.outcome, t.b.outcome));
  const count = (v: Verdict) => verdicts.filter((x) => x === v).length;
  return (
    <div className="stats">
      <Stat label="Outcomes improved" value={count("improved")} hint="Completed in B, not in A" />
      <Stat label="Outcomes regressed" value={count("regressed")} hint="Completed in A, not in B" />
      <Stat label="Outcomes unchanged" value={count("unchanged")} hint={`of ${c.twins.length} participants`} />
      {c.findings && (
        <>
          <Stat label="Findings only in A" value={c.findings.only_in_a.length} hint="Not seen in B" />
          <Stat label="Findings only in B" value={c.findings.only_in_b.length} hint="New in B" />
          <Stat label="Findings in both" value={c.findings.in_both} />
        </>
      )}
    </div>
  );
}

/** A run as the person picked it in the list above, so the header and the choice read the same. */
function runLabel(runs: RunListItem[] | undefined, id: string) {
  const run = runs?.find((r) => r.run_id === id);
  return run ? `${run.request.journey_snapshot?.name ?? run.request.journey} ${run.request.version}, ${when(run.created_at)}` : id;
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
