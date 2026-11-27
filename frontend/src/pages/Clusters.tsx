import { useState } from "react";
import { Link, useParams } from "react-router";
import { patch, post } from "../api";
import { useAction, useApi, useNames } from "../hooks";
import { useSession } from "../session";
import type { Cluster } from "../types";
import { Badge, Busy, Card, Empty, ErrorNote, Load, Page, Tag, when, words } from "../ui";

interface Aggregation {
  aggregation_version: string;
  input_fingerprint: string;
  llm_call_count: number;
  source_findings: number;
  completed_at: number;
  clusters: Cluster[];
  method: string;
}

export default function Clusters() {
  const { runId } = useParams();
  const { canWrite } = useSession();
  const data = useApi<Aggregation>(`/api/runs/${runId}/issue-clusters`);
  const rebuild = useAction();
  const [message, setMessage] = useState("");
  return (
    <Page
      title="Common issues across participants"
      back={{ to: `/runs/${runId}`, label: "Run overview" }}
      intro="Findings that point to one underlying problem, grouped. The original findings and their reviews are unchanged."
      actions={
        <>
          <Link className="button" to={`/runs/${runId}/findings`}>
            Individual findings
          </Link>
          {canWrite && (
            <Busy
              busy={rebuild.busy}
              onClick={() => rebuild.run(async () => {
                const r = await post<{ reused: boolean; clusters: number; llm_call_count: number }>(`/api/runs/${runId}/aggregate`);
                setMessage(r.reused ? "Nothing changed since the last build, so the stored result was kept (no LLM call)." : `Rebuilt ${r.clusters} groups with ${r.llm_call_count} LLM call(s).`);
                data.reload();
              })}
            >
              Rebuild
            </Busy>
          )}
        </>
      }
    >
      {message && (
        <p className="note ok" role="status">
          {message}
        </p>
      )}
      <ErrorNote message={rebuild.error} />
      <Load from={data}>
        {(a) => (
          <>
            <p className="muted small">
              {a.clusters.length} groups from {a.source_findings} findings. Built {when(a.completed_at)} with {a.aggregation_version}, {a.llm_call_count} LLM call(s).
            </p>
            <details>
              <summary>How findings are grouped and ranked</summary>
              <pre className="report">{a.method}</pre>
            </details>
            {a.clusters.length === 0 && <Empty>No findings, so nothing to group.</Empty>}
            {a.clusters.map((c) => (
              <ClusterCard key={c.id} runId={runId!} cluster={c} onChange={data.reload} />
            ))}
          </>
        )}
      </Load>
    </Page>
  );
}

function ClusterCard({ runId, cluster: c, onChange }: { runId: string; cluster: Cluster; onChange: () => void }) {
  const { canWrite } = useSession();
  const [comment, setComment] = useState("");
  const [title, setTitle] = useState("");
  const { busy, error, run, setError } = useAction();
  const name = useNames();
  const decide = (status: string, extra: Record<string, unknown> = {}) => {
    if (status === "rejected" && !comment.trim()) {
      setError("Say why the grouping is wrong.");
      return;
    }
    run(async () => {
      await patch(`/api/issue-clusters/${c.id}/review`, { status, comment: comment.trim(), ...(title.trim() ? { title: title.trim() } : {}), ...extra });
      setComment("");
      setTitle("");
      onChange();
    });
  };
  return (
    <Card
      title={c.title}
      aside={
        <div className="row">
          <Badge value={c.priority_score >= 80 ? "critical" : c.priority_score >= 60 ? "high" : c.priority_score >= 40 ? "medium" : "low"} label={`score ${c.priority_score}`} />
          <Badge value={c.review_status} />
        </div>
      }
    >
      <p className="row">
        <Tag>
          {c.frequency.participants} of {c.frequency.of} participants
        </Tag>
        <Tag>{c.members.length} finding(s)</Tag>
        {c.accessibility_specific && <Tag>accessibility</Tag>}
        {c.divergence && <Tag>{c.divergence}</Tag>}
        {c.uncertain && <Tag>grouping partly by wording: check it</Tag>}
      </p>
      {c.root_cause_hypothesis && (
        <p>
          <strong>Possible cause</strong> <span className="muted small">({c.hypothesis_source}; a hypothesis, not a finding)</span>: {c.root_cause_hypothesis}
        </p>
      )}
      <p>
        <strong>Recommendation:</strong> {c.recommendation}
      </p>
      <details>
        <summary>How each participant was affected</summary>
        <ul className="list">
          {Object.entries(c.impacts).map(([persona, impact]) => (
            <li key={persona}>
              <strong>{name(persona)}</strong>
              {impact.outcome && <Badge value={impact.outcome} />}
              <span>{impact.summary}</span>
              <span className="small">
                {impact.evidence.slice(0, 3).map((e) => (
                  <Link key={`${e.finding_id}${e.step}`} to={`/runs/${runId}/replay?persona=${persona}&step=${e.step}`}>
                    step {e.step}{" "}
                  </Link>
                ))}
              </span>
            </li>
          ))}
        </ul>
        <h3>Findings in this group</h3>
        <ul className="list">
          {c.members.map((m) => (
            <li key={m.finding_id}>
              <Badge value={m.severity} />
              <Link to={`/runs/${runId}/findings?finding=${m.finding_id}`}>
                {m.finding_id}: {m.title}
              </Link>
              {m.membership_confidence < 1 && <span className="muted small">membership {m.membership_confidence}</span>}
              {canWrite && c.members.length > 1 && (
                <button className="link" disabled={busy} onClick={() => decide(c.review_status, { remove_findings: [m.finding_id], comment: comment || "edited grouping" })}>
                  Remove from group
                </button>
              )}
            </li>
          ))}
          {c.removed_members?.map((m) => (
            <li key={m.finding_id} className="muted">
              <span>Removed: {m.title}</span>
              {canWrite && (
                <button className="link" disabled={busy} onClick={() => decide(c.review_status, { restore_findings: [m.finding_id], comment: comment || "edited grouping" })}>
                  Put back
                </button>
              )}
            </li>
          ))}
        </ul>
        <p className="muted small">
          Score factors: {Object.entries(c.priority_factors).map(([k, v]) => `${words(k)} ${String(v)}`).join(", ")}.
        </p>
        {c.review_history.length > 0 && (
          <ul className="list">
            {c.review_history.map((h, i) => (
              <li key={i}>
                <span className="muted small nowrap">{when(h.at)}</span>
                <span>
                  {h.by.name} set <strong>{h.status}</strong>
                  {h.comment && `: ${h.comment}`}
                </span>
              </li>
            ))}
          </ul>
        )}
      </details>
      {canWrite && (
        <div className="review">
          <input aria-label={`Comment on group ${c.title}`} placeholder="Comment (required to reject)" maxLength={1000} value={comment} onChange={(e) => setComment(e.target.value)} />
          <input aria-label={`New title for group ${c.title}`} placeholder="Rename (optional)" maxLength={160} value={title} onChange={(e) => setTitle(e.target.value)} />
          <button className="button" disabled={busy} onClick={() => decide("accepted")}>
            Accept
          </button>
          <button className="button" disabled={busy} onClick={() => decide("rejected")}>
            Reject grouping
          </button>
          <button className="button" disabled={busy} onClick={() => decide("resolved")}>
            Mark resolved
          </button>
        </div>
      )}
      <ErrorNote message={error} />
    </Card>
  );
}
