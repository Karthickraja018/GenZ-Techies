import { useState } from "react";
import { Link } from "react-router";
import { useApi, useNames } from "../hooks";
import type { Finding, FindingsReport, RunSummaryData } from "../types";
import { Badge, Bars, Empty, Load, Screenshot, Stat, Tag, percent, when } from "../ui";

const FILTERS = ["band", "category", "persona", "review"] as const;
type Filter = (typeof FILTERS)[number];
const LABEL: Record<Filter, string> = { band: "Priority", category: "Category", persona: "Participant", review: "Review" };
const valuesOf = (f: Finding, k: Filter): string[] =>
  k === "band" ? [f.priority_band] : k === "category" ? [f.category] : k === "review" ? [f.review_status] : f.personas;

/** The report as a page: cover, summary, charts, then findings as cards with their evidence. Print it from the browser. */
export function ReportView({ runId }: { runId: string }) {
  const summary = useApi<RunSummaryData>(`/api/runs/${runId}/summary`);
  const report = useApi<FindingsReport>(`/api/runs/${runId}/findings`);
  const name = useNames();
  const [filters, setFilters] = useState<Partial<Record<Filter, string>>>({});
  const [expand, setExpand] = useState(false);

  return (
    <Load from={report}>
      {(r) => (
        <Load from={summary}>
          {(s) => {
            const shown = r.findings.filter((f) => FILTERS.every((k) => !filters[k] || valuesOf(f, k).includes(filters[k]!)));
            return (
              <article className="report-view" aria-label="Report">
                <header className="cover">
                  <p className="eyebrow">UX findings report</p>
                  <h2 className="report-title">{s.journey_name}</h2>
                  <dl className="facts">
                    <dt>Application</dt>
                    <dd>{s.application ?? "Built-in demo shop"}{s.base_url && <> (<code>{s.base_url}</code>)</>}, version {s.version}</dd>
                    <dt>Date</dt>
                    <dd>{when(s.finished_at ?? s.created_at)}</dd>
                    <dt>Run</dt>
                    <dd><code>{s.run_id}</code></dd>
                  </dl>
                  <p className="verdict">{s.verdict}</p>
                  <div className="stats">
                    <Stat label="Completion" value={percent(s.completion.rate)} hint={`${s.completion.completed} of ${s.completion.eligible}`} />
                    <Stat label="Findings" value={s.findings.total} />
                    <Stat label="Waiting for review" value={s.findings.pending_review} />
                  </div>
                </header>

                {s.personas.length > 0 && (
                  <section aria-label="Participants" className="report-section">
                    <h3>Participants</h3>
                    <ul className="list">
                      {s.personas.map((p) => (
                        <li key={p.persona}>
                          <strong>{name(p.persona)}</strong>
                          <Badge value={p.outcome} />
                          <span className="muted small">{p.reason}</span>
                        </li>
                      ))}
                    </ul>
                  </section>
                )}

                {r.findings.length > 0 ? (
                  <>
                    <section aria-label="Findings by priority" className="report-section">
                      <h3>Findings by priority</h3>
                      <Bars title="" values={s.findings.by_band} toned />
                    </section>
                    <nav className="toc no-print" aria-label="Findings in this report">
                      <h3>Findings</h3>
                      <div className="filters">
                        {FILTERS.map((k) => (
                          <label key={k}>
                            {LABEL[k]}{" "}
                            <select value={filters[k] ?? ""} onChange={(e) => setFilters({ ...filters, [k]: e.target.value || undefined })}>
                              <option value="">All</option>
                              {[...new Set(r.findings.flatMap((f) => valuesOf(f, k)))].sort().map((v) => (
                                <option key={v} value={v}>{k === "persona" ? name(v) : v}</option>
                              ))}
                            </select>
                          </label>
                        ))}
                        <button type="button" className="button" aria-pressed={expand} onClick={() => setExpand(!expand)}>
                          {expand ? "Collapse all" : "Expand all"}
                        </button>
                        <button type="button" className="button" onClick={() => window.print()}>
                          Print
                        </button>
                      </div>
                      <ol className="toc-list">
                        {shown.map((f) => (
                          <li key={f.id}>
                            <a href={`#report-${f.id}`}>
                              <Badge value={f.priority_band} /> {f.title}
                            </a>
                          </li>
                        ))}
                      </ol>
                    </nav>
                  </>
                ) : (
                  <p className="note ok">No problems were reported for this run, so there are no findings to list.</p>
                )}

                {r.findings.length > 0 && shown.length === 0 && <Empty>No finding matches the filters.</Empty>}
                <div className="stack">
                  {[...shown].sort((a, b) => b.priority - a.priority).map((f) => (
                    <FindingBlock key={`${f.id}-${expand}`} runId={runId} f={f} open={expand || f.priority_band === "critical" || f.priority_band === "high"} />
                  ))}
                </div>
                <p className="muted small">{s.note}</p>
              </article>
            );
          }}
        </Load>
      )}
    </Load>
  );
}

function FindingBlock({ runId, f, open }: { runId: string; f: Finding; open: boolean }) {
  const name = useNames();
  const shot = f.evidence.find((e) => e.screenshot_url);
  return (
    <details id={`report-${f.id}`} className="finding-block" data-band={f.priority_band} open={open}>
      <summary>
        <Badge value={f.priority_band} label={`${f.priority_band} ${f.priority}`} /> <strong>{f.title}</strong>{" "}
        <span className="muted small">{f.page}</span> <Tag>{f.review_status}</Tag>
      </summary>
      <div className="split">
        <div>
          <p>{f.explanation}</p>
          <h4>Suggested fix</h4>
          <p>{f.suggested_fix}</p>
          <p className="muted small">
            {f.category}, severity {f.severity}. Seen by {f.personas.map(name).join(", ")}.
            {f.evidence[0] && (
              <>
                {" "}
                <Link to={`/runs/${runId}/replay?persona=${f.evidence[0].persona}&step=${f.evidence[0].step}`}>Open step {f.evidence[0].step} in the replay</Link>
              </>
            )}
          </p>
        </div>
        {shot && <Screenshot src={shot.screenshot_url} alt={`Screenshot for ${f.title}, step ${shot.step}`} />}
      </div>
    </details>
  );
}

