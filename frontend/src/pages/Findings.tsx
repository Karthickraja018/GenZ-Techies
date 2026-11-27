import { useEffect, useState } from "react";
import { Link, useParams, useSearchParams } from "react-router";
import { asset, patch, post } from "../api";
import { useAction, useApi, useNames } from "../hooks";
import { useSession } from "../session";
import type { Finding, FindingsReport, KnowledgeEntry, Run, ReviewStatus } from "../types";
import { Badge, Busy, Card, Empty, ErrorNote, Load, Page, Screenshot, Table, Tag, when } from "../ui";

const SOURCES = {
  rule: "Measured by a rule on recorded events",
  axe: "Automated accessibility check (axe-core)",
  llm: "AI judgement (inference, verify it)",
};
const FILTERS = [
  ["band", "Priority"],
  ["category", "Category"],
  ["review", "Review"],
  ["persona", "Participant"],
] as const;

const values = (f: Finding, key: string): string[] =>
  key === "band" ? [f.priority_band] : key === "category" ? [f.category] : key === "review" ? [f.review_status] : f.personas;

export default function Findings() {
  const { runId } = useParams();
  const [params, setParams] = useSearchParams();
  const report = useApi<FindingsReport>(`/api/runs/${runId}/findings`);
  const run = useApi<Run>(`/api/runs/${runId}`);
  const target = params.get("finding");
  const name = useNames();

  const set = (key: string, value: string) => {
    const next = new URLSearchParams(params);
    next.delete("finding");
    if (value) next.set(key, value);
    else next.delete(key);
    setParams(next, { replace: true });
  };

  return (
    <Page
      title="Findings and review"
      back={{ to: `/runs/${runId}`, label: "Run overview" }}
      intro="Ordered by priority. Accept what is real, reject what is not."
      actions={
        <>
          <Link className="button" to={`/runs/${runId}`}>
            Run summary and export
          </Link>
          <Link className="button" to={`/runs/${runId}/replay`}>
            Replay
          </Link>
        </>
      }
    >
      <Load from={report}>
        {(r) => {
          const shown = r.findings.filter((f) =>
            target ? f.id === target : FILTERS.every(([k]) => !params.get(k) || values(f, k).includes(params.get(k)!)),
          );
          const count = (s: ReviewStatus) => r.findings.filter((f) => f.review_status === s).length;
          return (
            <>
              <p role="status">
                {r.findings.length} findings: {count("pending")} pending, {count("accepted")} accepted, {count("rejected")}{" "}
                rejected. Priority = {Object.entries(r.weights).sort((a, b) => b[1] - a[1]).map(([k, w]) => `${w}×${k}`).join(" + ")} (S severity, I
                impact, F share of participants, C confidence).
              </p>
              {target ? (
                <p>
                  Showing one finding.{" "}
                  <button className="link" onClick={() => set("finding", "")}>
                    Show all
                  </button>
                </p>
              ) : (
                <div className="row filters">
                  {FILTERS.map(([key, label]) => (
                    <label key={key}>
                      {label}{" "}
                      <select value={params.get(key) ?? ""} onChange={(e) => set(key, e.target.value)}>
                        <option value="">All</option>
                        {[...new Set(r.findings.flatMap((f) => values(f, key)))].sort().map((v) => (
                          <option key={v} value={v}>
                            {key === "persona" ? name(v) : v}
                          </option>
                        ))}
                      </select>
                    </label>
                  ))}
                </div>
              )}
              {shown.length === 0 && <Empty>No finding matches.</Empty>}
              {shown.map((f) => (
                <FindingCard key={f.id} runId={runId!} projectId={run.data?.request.project_id ?? null} finding={f as Extended}
                  open={!!target} onChange={report.reload} />
              ))}
            </>
          );
        }}
      </Load>
    </Page>
  );
}

type Extended = Finding & {
  severity_rationale?: string;
  known_issue?: { id: string; title: string; status: string; confidence: number; basis: string; note?: string };
  previously_rejected?: { run_id: string; finding_id: string; reason: string; version: string; same_version: boolean };
  extra: Finding["extra"] & {
    timeline?: { step: number; request_id: string; method: string; url: string; sent_after_first_click_ms: number; status: number | null; failure: string | null; duration_ms: number | null }[];
    duplicate?: string;
    ground_truth?: { orders: number } | null;
  };
};

function Notes({ runId, finding, projectId }: { runId: string; finding: Extended; projectId: string | null }) {
  const { canWrite } = useSession();
  const notes = useApi<KnowledgeEntry[]>(`/api/runs/${runId}/findings/${finding.id}/notes`);
  const [text, setText] = useState("");
  const { busy, error, run } = useAction();
  return (
    <div>
      <h3>Notes and linked knowledge</h3>
      <Load from={notes}>
        {(rows) =>
          rows.length === 0 ? (
            <p className="muted small">None yet.</p>
          ) : (
            <ul className="list">
              {rows.map((n) => (
                <li key={n.id}>
                  <Tag>{n.item_type.replace("_", " ")}</Tag>
                  <Link to={`/knowledge/${n.id}`}>{n.title}</Link>
                  <span className="muted small">
                    {n.author.name}, {when(n.created_at)}: {n.content}
                  </span>
                </li>
              ))}
            </ul>
          )
        }
      </Load>
      {canWrite && (
        <div className="review">
          <input aria-label={`Note on ${finding.id}`} placeholder="Add a note for other testers…" maxLength={4000} value={text} onChange={(e) => setText(e.target.value)} />
          <button className="button" disabled={busy || !text.trim()} onClick={() => run(async () => {
            await post(`/api/runs/${runId}/findings/${finding.id}/notes`, { content: text.trim() });
            setText("");
            notes.reload();
          })}>
            Add note
          </button>
          {projectId && !finding.known_issue && (
            <button className="button" disabled={busy} onClick={() => run(async () => {
              await post(`/api/projects/${projectId}/knowledge`, { item_type: "known_issue", title: finding.title.slice(0, 160),
                content: finding.explanation, run_id: runId, finding_id: finding.id });
              notes.reload();
            })}>
              Track as known issue
            </button>
          )}
        </div>
      )}
      <ErrorNote message={error} />
    </div>
  );
}

function FindingCard({ runId, projectId, finding: f, open, onChange }: {
  runId: string;
  projectId: string | null;
  finding: Extended;
  open: boolean;
  onChange: () => void;
}) {
  const { canWrite } = useSession();
  const [comment, setComment] = useState("");
  const { busy, error, run, setError } = useAction();
  const [expanded, setExpanded] = useState(open);
  const [saved, setSaved] = useState<ReviewStatus>(); // shown while the list reloads
  const name = useNames();
  useEffect(() => setSaved(undefined), [f]);
  const status = saved ?? f.review_status;

  const [pressed, setPressed] = useState<ReviewStatus>();
  const decide = (status: ReviewStatus) => {
    setPressed(status);
    if (status === "rejected" && !comment.trim()) {
      setError("Say why you are rejecting it. The reason is kept with the finding.");
      return;
    }
    run(async () => {
      await patch(`/api/runs/${runId}/findings/${f.id}/review`, { status, comment: comment.trim() });
      setComment("");
      setSaved(status);
      onChange();
    });
  };

  return (
    <Card
      title={
        <>
          <span className="muted">{f.id}</span> {f.title}
        </>
      }
      aside={
        <div className="row">
          <Badge value={f.priority_band} label={`${f.priority_band} ${f.priority}`} />
          <Badge value={status} />
        </div>
      }
    >
      {f.known_issue && (
        <p className="note">
          Matches known issue <Link to={`/knowledge/${f.known_issue.id}`}>{f.known_issue.title}</Link> ({f.known_issue.status}; {f.known_issue.basis},
          confidence {f.known_issue.confidence}). {f.known_issue.note}
        </p>
      )}
      {f.previously_rejected && (
        <p className="note warn">
          Rejected before in <Link to={`/runs/${f.previously_rejected.run_id}/findings?finding=${f.previously_rejected.finding_id}`}>an earlier run</Link>{" "}
          (version {f.previously_rejected.version}{f.previously_rejected.same_version ? ", same version" : ", a different version: re-evaluate"}):
          "{f.previously_rejected.reason}". It is shown again so you can decide.
        </p>
      )}
      <p>{f.explanation}</p>
      <p>
        <strong>Suggested fix:</strong> {f.suggested_fix}
      </p>
      <p className="row">
        <Tag>{f.category}</Tag>
        <Tag>{SOURCES[f.source]}</Tag>
        <span className="muted small">
          Page {f.page}. Participants: {f.personas.map(name).join(", ")}.
        </span>
      </p>
      <details open={open} onToggle={(e) => setExpanded(e.currentTarget.open)}>
        <summary>Evidence, scoring, notes and review history</summary>
        <dl className="facts">
          <dt>Recorded detail</dt>
          <dd>{f.detail}</dd>
          <dt>Rule</dt>
          <dd>{f.rule}</dd>
          <dt>Severity</dt>
          <dd>
            {f.severity}: {f.severity_rationale ?? "rule-based"} (S {f.severity_score}, I {f.business_impact}, F {f.frequency}, C {f.confidence})
          </dd>
          <dt>User impact</dt>
          <dd>{f.business_impact_note}</dd>
          <dt>Text written by</dt>
          <dd>{f.text_source === "template" ? "fixed template" : f.text_source}</dd>
          {f.extra.help_url && (
            <>
              <dt>Guidance</dt>
              <dd>
                <a href={f.extra.help_url} target="_blank" rel="noreferrer">
                  Rule documentation
                </a>
              </dd>
            </>
          )}
          {f.extra.examples?.length ? (
            <>
              <dt>Elements ({f.extra.node_count})</dt>
              <dd>
                {f.extra.examples.map((x, i) => (
                  <code key={i} className="block">
                    {x}
                  </code>
                ))}
              </dd>
            </>
          ) : null}
        </dl>
        {f.extra.timeline && (
          <>
            <h3>Click and request timeline</h3>
            <p>
              Duplicate side effect: <strong>{f.extra.duplicate}</strong>
              {f.extra.ground_truth ? ` (demo backend recorded ${f.extra.ground_truth.orders} orders)` : " (no server records available)"}.
            </p>
            <Table label={`Timeline of ${f.id}`} head={["After first click", "Step", "Request", "Reply", "Took"]}>
              {f.extra.timeline.map((t) => (
                <tr key={t.request_id}>
                  <td className="num">{t.sent_after_first_click_ms} ms</td>
                  <td>
                    <Link to={`/runs/${runId}/replay?persona=${f.evidence[0].persona}&step=${t.step}`}>step {t.step}</Link>
                  </td>
                  <td>
                    <code>
                      {t.method} {t.url}
                    </code>
                  </td>
                  <td>{t.status ?? t.failure ?? "no reply recorded"}</td>
                  <td className="num">{t.duration_ms === null ? "-" : `${t.duration_ms} ms`}</td>
                </tr>
              ))}
            </Table>
          </>
        )}
        <div className="shots">
          {f.evidence.map((e, i) => (
            <figure key={i}>
              <Screenshot src={e.screenshot_url && asset(e.screenshot_url)} alt={`Evidence: ${e.persona}, step ${e.step}`} />
              <figcaption>
                <Link to={`/runs/${runId}/replay?persona=${e.persona}&step=${e.step}`}>
                  {name(e.persona)}, step {e.step} in replay
                </Link>
              </figcaption>
            </figure>
          ))}
        </div>
        {f.review_history.length > 0 && (
          <ul className="list">
            {f.review_history.map((h, i) => (
              <li key={i}>
                <span className="muted small nowrap">{when(h.at)}</span>
                <span>
                  {h.reviewer} set <strong>{h.status}</strong>
                  {h.comment && `: ${h.comment}`}
                </span>
              </li>
            ))}
          </ul>
        )}
        {expanded && <Notes runId={runId} finding={f} projectId={projectId} />}
      </details>
      {canWrite && <div className="review">
        <input
          aria-label={`Review comment for ${f.id}`}
          placeholder="Comment (required to reject)…"
          maxLength={1000}
          value={comment}
          onChange={(e) => setComment(e.target.value)}
        />
        <Busy busy={busy && pressed === "accepted"} disabled={busy} onClick={() => decide("accepted")}>
          Accept
        </Busy>
        <Busy busy={busy && pressed === "rejected"} disabled={busy} onClick={() => decide("rejected")}>
          Reject
        </Busy>
        {status !== "pending" && (
          <Busy busy={busy && pressed === "pending"} disabled={busy} onClick={() => decide("pending")}>
            Reset to pending
          </Busy>
        )}
      </div>}
      <ErrorNote message={error} />
    </Card>
  );
}
