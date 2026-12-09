import { useEffect, useMemo, useState } from "react";
import { Link, useParams, useSearchParams } from "react-router";
import { asset, patch, post } from "../api";
import { useAction, useApi, useNames } from "../hooks";
import { Icon } from "../icons";
import { useSession } from "../session";
import type { Finding, FindingsReport, KnowledgeEntry, Run, ReviewStatus } from "../types";
import { RerunButton, RerunPanel } from "../components/Rerun";
import { Badge, Busy, Card, Empty, ErrorNote, iconOf, Load, Meter, Page, Screenshot, Tag, toneOf, when } from "../ui";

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
      intro="Written by an AI model from the recorded sessions, ordered by priority. Accept what is real, reject what is not."
      actions={
        <>
          <Link className="button" to={`/runs/${runId}`}>
            Run summary and export
          </Link>
          <Link className="button" to={`/runs/${runId}/replay`}>
            Replay
          </Link>
          {report.data?.findings.some((f) => f.review_status === "accepted") && <RerunButton label="Rerun to verify fixes" />}
        </>
      }
    >
      <RerunPanel runId={runId!} />
      <Load from={report}>
        {(r) => {
          const shown = r.findings.filter((f) =>
            target ? f.id === target : FILTERS.every(([k]) => !params.get(k) || values(f, k).includes(params.get(k)!)),
          );
          const count = (s: ReviewStatus) => r.findings.filter((f) => f.review_status === s).length;
          return (
            <>
              <div className="filters">
                <p role="status">
                  <strong>{r.findings.length} findings</strong>
                </p>
                <div className="grow">
                  <Meter values={{ accepted: count("accepted"), rejected: count("rejected"), pending: count("pending") }} />
                </div>
              </div>
              {r.warnings.map((w) => (
                <p key={w} className="note warn">
                  {w}
                </p>
              ))}
              {r.notes?.map((n) => (
                <p key={n} className="note">
                  {n}
                </p>
              ))}
              {r.without_screenshots.length > 0 && (
                <p className="note warn">
                  A text-only model analysed {r.without_screenshots.map(name).join(", ")}, so their screenshots were not reviewed.
                </p>
              )}
              {target ? (
                <p>
                  Showing one finding.{" "}
                  <button className="link" onClick={() => set("finding", "")}>
                    Show all
                  </button>
                </p>
              ) : (
                <div className="filters">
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
              {!target && !!r.discarded?.length && (
                <details className="note">
                  <summary>{r.discarded.length} finding(s) discarded by the screenshot check</summary>
                  <ul className="list">
                    {r.discarded.map((d) => (
                      <li key={d.id}>
                        <strong>{d.title}</strong>
                        <span className="muted small">
                          {d.page}: {d.verification?.reason}
                        </span>
                      </li>
                    ))}
                  </ul>
                </details>
              )}
              {shown.length > 0 && (
                <Triage runId={runId!} projectId={run.data?.request.project_id ?? null} shown={shown as Extended[]} open={!!target} onChange={report.reload} />
              )}
            </>
          );
        }}
      </Load>
    </Page>
  );
}

/** The finding nearest the top of the screen, so the index can show where the reader is. */
function useCurrent(ids: string[]) {
  const [current, setCurrent] = useState<string>();
  const key = ids.join(",");
  useEffect(() => {
    const list = key ? key.split(",") : [];
    if (list.length < 2 || typeof IntersectionObserver === "undefined") return;
    const visible = new Map<string, boolean>();
    const watcher = new IntersectionObserver(
      (entries) => {
        entries.forEach((e) => visible.set(e.target.id, e.isIntersecting));
        const first = list.find((id) => visible.get(`finding-${id}`));
        if (first) setCurrent(first);
      },
      { rootMargin: "0px 0px -60% 0px" },
    );
    list.forEach((id) => {
      const card = document.getElementById(`finding-${id}`);
      if (card) watcher.observe(card);
    });
    return () => watcher.disconnect();
  }, [key]);
  return current;
}

/** An index of the findings beside the findings themselves, so a long list can be scanned and a decision made in place. */
function Triage({ runId, projectId, shown, open, onChange }: {
  runId: string;
  projectId: string | null;
  shown: Extended[];
  open: boolean;
  onChange: () => void;
}) {
  const ids = useMemo(() => shown.map((f) => f.id), [shown]);
  const current = useCurrent(ids);
  return (
    <div className={shown.length > 1 ? "triage" : "stack"}>
      {shown.length > 1 && (
        <ul className="triage-index" aria-label="Findings by priority">
          {shown.map((f) => (
            <li key={f.id}>
              <button type="button" aria-current={f.id === current || undefined} onClick={() => jump(f.id)}>
                <span className="index-meta">
                  <Badge value={f.priority_band} label={`${f.priority_band} ${f.priority}`} />
                  {/* the review state is shown by its icon here and in words on the finding itself */}
                  <span className={`index-status t-${toneOf(f.review_status)}`} title={`Review: ${f.review_status}`}>
                    <Icon name={iconOf(f.review_status)} size={14} />
                  </span>
                </span>
                <span className="index-title">
                  <span className="muted mono">{f.id}</span> {f.title}
                </span>
              </button>
            </li>
          ))}
        </ul>
      )}
      <div className="stack">
        {shown.map((f) => (
          <FindingCard key={f.id} runId={runId} projectId={projectId} finding={f} open={open} onChange={onChange} />
        ))}
      </div>
    </div>
  );
}

/** Bring a finding into view and move the keyboard to it. */
function jump(id: string) {
  const card = document.getElementById(`finding-${id}`);
  card?.scrollIntoView({ block: "start", behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth" });
  card?.querySelector<HTMLElement>("summary")?.focus({ preventScroll: true });
}

type Extended = Finding & {
  known_issue?: { id: string; title: string; status: string; basis: string; note?: string };
  previously_rejected?: { run_id: string; finding_id: string; reason: string; version: string; same_version: boolean };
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
      id={`finding-${f.id}`}
      className={`band-${f.priority_band}`}
      title={
        <>
          <span className="muted mono">{f.id}</span> {f.title}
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
          Matches known issue <Link to={`/knowledge/${f.known_issue.id}`}>{f.known_issue.title}</Link> ({f.known_issue.status}; {f.known_issue.basis}).{" "}
          {f.known_issue.note}
        </p>
      )}
      {f.jira && (
        <p className="note">
          Exported to Jira as{" "}
          <a href={f.jira.url} target="_blank" rel="noreferrer">
            {f.jira.key}
          </a>
          . Exporting again skips it.
        </p>
      )}
      {f.previously_rejected && (
        <p className="note warn">
          Rejected before in <Link to={`/runs/${f.previously_rejected.run_id}/findings?finding=${f.previously_rejected.finding_id}`}>an earlier run</Link>{" "}
          (version {f.previously_rejected.version}{f.previously_rejected.same_version ? ", same version" : ", a different version: re-evaluate"}):
          "{f.previously_rejected.reason}". It is shown again so you can decide.
        </p>
      )}
      <div className="finding">
      <div>
      <p>{f.explanation}</p>
      <div className="remedy">
        <span className="remedy-label">Recommended remediation</span>
        <p>{f.suggested_fix}</p>
      </div>
      <p className="row">
        <Tag>{f.category}</Tag>
        <Tag>AI judgement: verify it in the replay</Tag>
        {f.agreement && f.agreement.of > 1 && (
          <Tag>
            found in {f.agreement.seen} of {f.agreement.of} analyses
          </Tag>
        )}
        {f.verification && f.verification.verdict !== "not checked" && <Tag>screenshot check: {f.verification.verdict}</Tag>}
        <span className="muted small">
          Page {f.page}. Participants: {f.personas.map(name).join(", ")}.
        </span>
      </p>
      <details open={open} onToggle={(e) => setExpanded(e.currentTarget.open)}>
        <summary>Evidence, scoring, notes and review history</summary>
        <dl className="facts">
          <dt>Recorded detail</dt>
          <dd>{f.detail}</dd>
          <dt>Severity</dt>
          <dd>
            {f.severity}, priority {f.priority}. {f.severity_rationale}
          </dd>
          <dt>User impact</dt>
          <dd>{f.business_impact_note}</dd>
          <dt>Written by</dt>
          <dd>{f.model}</dd>
          {f.verification && (
            <>
              <dt>Screenshot check</dt>
              <dd>
                {f.verification.verdict}
                {f.verification.step !== undefined && ` (step ${f.verification.step})`}: {f.verification.reason}
                {f.verification.removed_participants?.map((p) => (
                  <span key={p} className="block">
                    Removed for {name(p)}: their screenshot contradicts it ({f.verification!.by_participant?.[p]?.reason}).
                  </span>
                ))}
              </dd>
            </>
          )}
        </dl>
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
      </div>
      <div className="finding-side">
      {f.evidence[0] && (
        <Screenshot src={f.evidence[0].screenshot_url && asset(f.evidence[0].screenshot_url)} alt={`First evidence for ${f.id}`} />
      )}
      {canWrite && <div className="review">
        <input
          aria-label={`Review comment for ${f.id}`}
          placeholder="Comment (required to reject)…"
          maxLength={1000}
          value={comment}
          onChange={(e) => setComment(e.target.value)}
        />
        <Busy className="button primary" busy={busy && pressed === "accepted"} disabled={busy} onClick={() => decide("accepted")}>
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
      </div>
      </div>
    </Card>
  );
}
