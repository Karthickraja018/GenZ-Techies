import { useState, type FormEvent } from "react";
import { Link, useParams } from "react-router";
import { patch, post } from "../api";
import { useAction, useApi } from "../hooks";
import { useSession } from "../session";
import type { KnowledgeEntry } from "../types";
import { Badge, Busy, Card, Empty, ErrorNote, Field, Load, Page, Table, Tag, when, words } from "../ui";

const TYPES: [KnowledgeEntry["item_type"], string][] = [
  ["tester_note", "Tester note"],
  ["known_issue", "Known issue"],
  ["handoff", "Handoff for the next session"],
  ["fix_note", "Fix note"],
];
const ISSUE_STATES = ["open", "in_progress", "fixed", "verified", "wont_fix"];

interface Summary {
  text: string;
  runs: { run_id: string; journey: string; version: string; status: string; created_at: number }[];
  status_changes: { id: string; title: string; from: string; to: string; by: string; reason: string; at: number }[];
  notes_added: { id: string; type: string; title: string; by: string; at: number }[];
  open_work: { type: string; id: string; title: string; status: string; severity: string | null; owner: string; link: string }[];
}

interface Hit {
  type: string;
  id: string;
  title: string;
  status: string;
  source_type: string;
  at: number;
  link: string;
  version?: string;
  comment?: string;
}

interface Recurring {
  title: string;
  journey: string;
  runs: number;
  versions: string[];
  in_latest_run: boolean;
  note: string | null;
  occurrences: { run_id: string; version: string; participants: number }[];
}

export function NewItem({ projectId, onSaved }: { projectId: string; onSaved: () => void }) {
  const [type, setType] = useState<KnowledgeEntry["item_type"]>("tester_note");
  const [title, setTitle] = useState("");
  const [content, setContent] = useState("");
  const [severity, setSeverity] = useState("");
  const [owner, setOwner] = useState("");
  const [version, setVersion] = useState("");
  const { busy, error, run } = useAction();
  const save = (e: FormEvent) => {
    e.preventDefault();
    run(async () => {
      await post(`/api/projects/${projectId}/knowledge`, {
        item_type: type,
        title,
        content,
        owner,
        app_version: version,
        ...(type === "known_issue" && severity ? { severity } : {}),
      });
      setTitle("");
      setContent("");
      onSaved();
    });
  };
  return (
    <form className="form" onSubmit={save}>
      <Field label="Type">
        <select value={type} onChange={(e) => setType(e.target.value as KnowledgeEntry["item_type"])}>
          {TYPES.map(([value, label]) => (
            <option key={value} value={value}>
              {label}
            </option>
          ))}
        </select>
      </Field>
      <Field label="Title">
        <input required maxLength={160} value={title} onChange={(e) => setTitle(e.target.value)} />
      </Field>
      <Field label="Details" hint="What you saw, how to reproduce it, and which version.">
        <textarea rows={4} maxLength={4000} value={content} onChange={(e) => setContent(e.target.value)} />
      </Field>
      <div className="row">
        {type === "known_issue" && (
          <label>
            Severity{" "}
            <select value={severity} onChange={(e) => setSeverity(e.target.value)}>
              <option value="">not set</option>
              <option>critical</option>
              <option>high</option>
              <option>medium</option>
              <option>low</option>
            </select>
          </label>
        )}
        <label>
          Owner <input maxLength={60} value={owner} onChange={(e) => setOwner(e.target.value)} />
        </label>
        <label>
          Version <input maxLength={40} size={8} value={version} onChange={(e) => setVersion(e.target.value)} />
        </label>
      </div>
      <ErrorNote message={error} />
      <Busy className="button primary" busy={busy}>
        Save
      </Busy>
    </form>
  );
}

const TAB_NAMES = ["summary", "knowledge", "search", "recurring"] as const;

export function ProjectKnowledge({ projectId }: { projectId: string }) {
  const { canWrite } = useSession();
  const [tab, setTab] = useState<(typeof TAB_NAMES)[number]>("summary");
  const [type, setType] = useState("");
  const [status, setStatus] = useState("");
  const [query, setQuery] = useState("");
  const [search, setSearch] = useState("");
  const items = useApi<KnowledgeEntry[]>(
    `/api/projects/${projectId}/knowledge?${new URLSearchParams({ ...(type ? { item_type: type } : {}), ...(status ? { status } : {}) })}`,
  );
  const summary = useApi<Summary>(tab === "summary" ? `/api/projects/${projectId}/summary` : null);
  const hits = useApi<Hit[]>(tab === "search" && search ? `/api/projects/${projectId}/search?q=${encodeURIComponent(search)}` : null);
  const recurring = useApi<Recurring[]>(tab === "recurring" ? `/api/projects/${projectId}/recurring-issues` : null);

  return (
    <>
      <div className="tabs" role="group" aria-label="Project knowledge">
        {TAB_NAMES.map((t) => (
          <button key={t} aria-pressed={t === tab} onClick={() => setTab(t)}>
            {{ summary: "Last 7 days and open work", knowledge: "Notes and known issues", search: "Search", recurring: "Recurring issues" }[t]}
          </button>
        ))}
      </div>
      {tab === "summary" && (
        <Load from={summary}>
          {(s) => (
            <>
              <p role="status">{s.text}</p>
              <div className="grid">
                <Card title="Carried forward: still open">
                  {s.open_work.length === 0 && <Empty>Nothing open.</Empty>}
                  <ul className="list">
                    {s.open_work.map((w) => (
                      <li key={`${w.type}${w.id}`}>
                        <Tag>{words(w.type)}</Tag>
                        {w.severity && <Badge value={w.severity} />}
                        <Link to={w.link}>{w.title}</Link>
                        <span className="muted small">
                          {w.status}
                          {w.owner && `, owner ${w.owner}`}
                        </span>
                      </li>
                    ))}
                  </ul>
                </Card>
                <Card title="What happened">
                  <ul className="list">
                    {s.status_changes.map((c, i) => (
                      <li key={i}>
                        <span className="muted small nowrap">{when(c.at)}</span>
                        <Link to={`/knowledge/${c.id}`}>{c.title}</Link>
                        <span>
                          {c.from} → {c.to} by {c.by}: {c.reason}
                        </span>
                      </li>
                    ))}
                    {s.notes_added.map((n) => (
                      <li key={n.id}>
                        <span className="muted small nowrap">{when(n.at)}</span>
                        <Tag>{words(n.type)}</Tag>
                        <Link to={`/knowledge/${n.id}`}>{n.title}</Link>
                        <span className="muted small">by {n.by}</span>
                      </li>
                    ))}
                    {s.runs.map((r) => (
                      <li key={r.run_id}>
                        <span className="muted small nowrap">{when(r.created_at)}</span>
                        <Link to={`/runs/${r.run_id}`}>
                          Run: {r.journey} on {r.version}
                        </Link>
                        <Badge value={r.status} />
                      </li>
                    ))}
                  </ul>
                  {!s.status_changes.length && !s.notes_added.length && !s.runs.length && <Empty>No activity in this period.</Empty>}
                </Card>
              </div>
            </>
          )}
        </Load>
      )}
      {tab === "knowledge" && (
        <div className={canWrite ? "split" : "stack"}>
          <Card title="Notes and known issues">
            <div className="filters">
              <label>
                Type{" "}
                <select value={type} onChange={(e) => setType(e.target.value)}>
                  <option value="">All</option>
                  {TYPES.map(([v, l]) => (
                    <option key={v} value={v}>
                      {l}
                    </option>
                  ))}
                </select>
              </label>
              <label>
                Status{" "}
                <select value={status} onChange={(e) => setStatus(e.target.value)}>
                  <option value="">All</option>
                  {[...ISSUE_STATES, "active", "archived"].map((s) => (
                    <option key={s}>{s}</option>
                  ))}
                </select>
              </label>
            </div>
            <Load from={items}>
              {(rows) =>
                rows.length === 0 ? (
                  <Empty>Nothing recorded yet.</Empty>
                ) : (
                  <Table label="Knowledge items" head={["Item", "Status", "Source", "Updated"]}>
                    {rows.map((i) => (
                      <tr key={i.id}>
                        <td>
                          <Tag>{words(i.item_type)}</Tag> <Link to={`/knowledge/${i.id}`}>{i.title}</Link>
                        </td>
                        <td>
                          <Badge value={i.status === "verified" ? "done" : i.status === "open" ? "blocked" : "pending"} label={i.status} />
                        </td>
                        <td>
                          {i.source_type}, {i.author.name}
                        </td>
                        <td>{when(i.updated_at)}</td>
                      </tr>
                    ))}
                  </Table>
                )
              }
            </Load>
          </Card>
          {canWrite && (
            <Card title="Add">
              <NewItem projectId={projectId} onSaved={items.reload} />
            </Card>
          )}
        </div>
      )}
      {tab === "search" && (
        <Card title="Search notes, issues, findings and review comments">
          <form
            className="row"
            onSubmit={(e) => {
              e.preventDefault();
              setSearch(query);
            }}
          >
            <input type="search" aria-label="Search text" value={query} onChange={(e) => setQuery(e.target.value)} />
            <button className="button">Search</button>
          </form>
          <Load from={hits}>
            {(rows) =>
              rows.length === 0 ? (
                <Empty>No matches.</Empty>
              ) : (
                <ul className="list">
                  {rows.map((h) => (
                    <li key={`${h.type}${h.id}`}>
                      <Tag>{words(h.type)}</Tag>
                      <Link to={h.link}>{h.title}</Link>
                      <span className="muted small">
                        {h.status}, {words(h.source_type)}
                        {h.version && `, version ${h.version}`}, {when(h.at)}
                        {h.comment && `: "${h.comment}"`}
                      </span>
                    </li>
                  ))}
                </ul>
              )
            }
          </Load>
        </Card>
      )}
      {tab === "recurring" && (
        <Card title="Issues seen in more than one run">
          <Load from={recurring}>
            {(rows) =>
              rows.length === 0 ? (
                <Empty>No issue has appeared in two runs yet.</Empty>
              ) : (
                <Table label="Recurring issues" head={["Issue", "Journey", "Runs", "Versions", "Latest run"]}>
                  {rows.map((r, i) => (
                    <tr key={i}>
                      <td>
                        <Link to={`/runs/${r.occurrences[r.occurrences.length - 1].run_id}/clusters`}>{r.title}</Link>
                      </td>
                      <td>{r.journey}</td>
                      <td className="num">{r.runs}</td>
                      <td>{r.versions.join(", ")}</td>
                      <td>{r.in_latest_run ? "still present" : r.note}</td>
                    </tr>
                  ))}
                </Table>
              )
            }
          </Load>
        </Card>
      )}
    </>
  );
}

export function KnowledgeItem() {
  const { itemId } = useParams();
  const { canWrite } = useSession();
  const item = useApi<KnowledgeEntry>(`/api/knowledge/${itemId}`, undefined, true);
  const [status, setStatus] = useState("");
  const [reason, setReason] = useState("");
  const [owner, setOwner] = useState<string>();
  const [runId, setRunId] = useState("");
  const [confirmed, setConfirmed] = useState(false);
  const { busy, error, run } = useAction();

  return (
    <Page title={item.data?.title ?? "Knowledge item"} intro={item.data && `${words(item.data.item_type)} by ${item.data.author.name}, ${when(item.data.created_at)}`}>
      <Load from={item}>
        {(i) => {
          const states = i.item_type === "known_issue" ? ISSUE_STATES : ["active", "archived"];
          return (
            <>
              <div className={canWrite ? "split" : "stack"}>
                <Card title="Details" aside={<Badge value={i.status === "verified" ? "done" : "pending"} label={i.status} />}>
                  <p className="prewrap">{i.content || "No details."}</p>
                  <dl className="facts">
                    <dt>Source</dt>
                    <dd>{words(i.source_type)}</dd>
                    {i.severity && (
                      <>
                        <dt>Severity</dt>
                        <dd>{i.severity}</dd>
                      </>
                    )}
                    <dt>Owner</dt>
                    <dd>{i.owner || "-"}</dd>
                    <dt>Version</dt>
                    <dd>{i.app_version || "-"}</dd>
                    {i.page && (
                      <>
                        <dt>Page</dt>
                        <dd>{i.page}</dd>
                      </>
                    )}
                    {i.run_id && (
                      <>
                        <dt>Linked to</dt>
                        <dd>
                          <Link to={i.finding_id ? `/runs/${i.run_id}/findings?finding=${i.finding_id}` : `/runs/${i.run_id}`}>
                            {i.finding_id ? `finding ${i.finding_id}` : "run"} of {i.run_id}
                          </Link>
                        </dd>
                      </>
                    )}
                    {i.verification && (
                      <>
                        <dt>Verified</dt>
                        <dd>
                          by {i.verification.by.name} {when(i.verification.at)}
                          {i.verification.run_id ? (
                            <>
                              {" "}
                              using <Link to={`/runs/${i.verification.run_id}`}>a later run</Link>
                            </>
                          ) : (
                            " by explicit confirmation"
                          )}
                        </dd>
                      </>
                    )}
                  </dl>
                </Card>
                {canWrite && (
                  <Card title="Update">
                    <form
                      className="form"
                      onSubmit={(e) => {
                        e.preventDefault();
                        run(async () => {
                          await patch(`/api/knowledge/${i.id}`, {
                            ...(status && status !== i.status ? { status } : {}),
                            ...(owner !== undefined && owner !== i.owner ? { owner } : {}),
                            reason,
                            ...(status === "verified" ? { verification_run_id: runId || null, reviewer_confirmed: confirmed } : {}),
                          });
                          setReason("");
                          setStatus("");
                          item.reload();
                        });
                      }}
                    >
                      <Field label="Status">
                        <select value={status || i.status} onChange={(e) => setStatus(e.target.value)}>
                          {states.map((s) => (
                            <option key={s}>{s}</option>
                          ))}
                        </select>
                      </Field>
                      <Field label="Owner">
                        <input maxLength={60} value={owner ?? i.owner} onChange={(e) => setOwner(e.target.value)} />
                      </Field>
                      {status === "verified" && (
                        <fieldset>
                          <legend>Evidence that it is fixed</legend>
                          <label className="check">
                            <input type="radio" name="evidence" checked={!!runId} disabled={!i.absent_in.length} onChange={() => setRunId(i.absent_in[i.absent_in.length - 1]?.run_id ?? "")} />
                            A later run where it was not observed
                          </label>
                          {runId && (
                            <select aria-label="Run" value={runId} onChange={(e) => setRunId(e.target.value)}>
                              {i.absent_in.map((a) => (
                                <option key={a.run_id} value={a.run_id}>
                                  {a.run_id} (version {a.version})
                                </option>
                              ))}
                            </select>
                          )}
                          <label className="check">
                            <input type="checkbox" checked={confirmed} onChange={(e) => setConfirmed(e.target.checked)} />I checked it myself and confirm
                            the fix
                          </label>
                        </fieldset>
                      )}
                      <Field label="Reason for the change" hint="Kept with the old value in the history.">
                        <input required maxLength={500} value={reason} onChange={(e) => setReason(e.target.value)} />
                      </Field>
                      <ErrorNote message={error} />
                      <Busy className="button primary" busy={busy}>
                        Save change
                      </Busy>
                    </form>
                  </Card>
                )}
              </div>
              {i.item_type === "known_issue" && (
                <div className="grid">
                  <Card title={`Seen in ${i.evidence.length} run(s)`}>
                    {i.evidence.length === 0 && <Empty>No run has matched it yet.</Empty>}
                    <ul className="list">
                      {i.evidence.map((e, n) => (
                        <li key={n}>
                          <Link to={`/runs/${e.run_id}/findings?finding=${e.finding_id}`}>
                            {e.finding_id} in {e.run_id}
                          </Link>
                          <span className="muted small">
                            version {e.version}
                          </span>
                        </li>
                      ))}
                    </ul>
                  </Card>
                  <Card title="Not observed in">
                    {i.absent_in.length === 0 && <Empty>Every later run still showed it, or none has run.</Empty>}
                    <ul className="list">
                      {i.absent_in.map((a) => (
                        <li key={a.run_id}>
                          <Link to={`/runs/${a.run_id}`}>{a.run_id}</Link>
                          <span className="muted small">version {a.version}</span>
                        </li>
                      ))}
                    </ul>
                    <p className="muted small">Not being observed is not proof; a person decides whether it is verified.</p>
                  </Card>
                </div>
              )}
              <Card title="Change history" className="fill">
                {i.revisions.length === 0 && <Empty>No changes since it was created.</Empty>}
                <ul className="list">
                  {i.revisions.map((r, n) => (
                    <li key={n}>
                      <span className="muted small nowrap">{when(r.at)}</span>
                      <span>
                        {r.by.name}:{" "}
                        {Object.entries(r.changes)
                          .map(([k, [a, b]]) => `${k} ${String(a || "-")} → ${String(b || "-")}`)
                          .join("; ")}
                        . {r.reason}
                      </span>
                    </li>
                  ))}
                </ul>
              </Card>
            </>
          );
        }}
      </Load>
    </Page>
  );
}
