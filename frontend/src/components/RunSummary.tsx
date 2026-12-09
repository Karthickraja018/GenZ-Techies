import { Link } from "react-router";
import { useApi, useNames } from "../hooks";
import type { RunSummaryData } from "../types";
import { Badge, Card, Load, percent, Stat } from "../ui";

const BANDS = ["critical", "high", "medium", "low"] as const;

const duration = (s: number | null) => (s === null ? "n/a" : s >= 60 ? `${Math.floor(s / 60)} min ${s % 60} s` : `${s} s`);

/** The headline of a finished run: verdict, numbers, top issues. Read from /api/runs/{id}/summary. */
export function RunSummary({ runId }: { runId: string }) {
  const summary = useApi<RunSummaryData>(`/api/runs/${runId}/summary`);
  const name = useNames();
  return (
    <Load from={summary} rows={3}>
      {(s) => (
        <Card title="Run summary" id="summary">
          <p className="verdict">{s.verdict}</p>
          <div className="stats">
            <Stat label="Completion" value={percent(s.completion.rate)} hint={`${s.completion.completed} of ${s.completion.eligible} participants`} />
            <Stat label="Findings" value={s.findings.total} to={`/runs/${runId}/findings`} hint={`${s.findings.pending_review} waiting for review`} />
            <Stat label="Duration" value={duration(s.duration_s)} hint={s.tokens === null ? undefined : `${s.tokens.toLocaleString()} AI tokens`} />
            {s.previous && (
              <Stat
                label="Since previous run"
                value={s.previous.completion_change === null ? "n/a" : `${s.previous.completion_change > 0 ? "+" : ""}${Math.round(s.previous.completion_change * 100)} pts`}
                to={`/compare?a=${s.previous.run_id}&b=${runId}`}
                hint="completion"
              />
            )}
          </div>
          <p className="row" aria-label="Findings by priority">
            {BANDS.map((b) => (
              <span key={b} className="chip" data-band={b}>
                {b}: {s.findings.by_band[b]}
              </span>
            ))}
          </p>
          {s.findings.top.length > 0 && (
            <>
              <h3>Top issues</h3>
              <ol className="list">
                {s.findings.top.map((f) => (
                  <li key={f.id}>
                    <Badge value={f.priority_band} />
                    <Link to={`/runs/${runId}/findings?finding=${f.id}`}>{f.title}</Link>
                    <span className="muted small">{f.page}</span>
                  </li>
                ))}
              </ol>
            </>
          )}
          {s.stopped_pages.length > 0 && (
            <p className="muted small">
              Participants stopped at: {s.stopped_pages.map((p) => `${p.page} (${p.stopped})`).join(", ")}.
            </p>
          )}
          <p className="muted small">
            {s.personas.map((p) => `${name(p.persona)}: ${p.outcome}`).join(" · ")}. {s.note}
          </p>
        </Card>
      )}
    </Load>
  );
}
