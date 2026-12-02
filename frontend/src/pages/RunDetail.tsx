import { useState } from "react";
import { Link, useNavigate, useParams } from "react-router";
import { download, getText, post, remove } from "../api";
import { useAction, useApi, useNames } from "../hooks";
import { useSession } from "../session";
import type { Briefing, FindingsReport, LlmUsage, Project, Run, RunMetrics } from "../types";
import { Badge, Busy, Card, Confirm, Empty, ErrorNote, isActive, Load, Page, Stat, Table, Tag, Trace, when, words } from "../ui";

type FullRun = Run & {
  cancel_requested?: boolean;
  heartbeat_at?: number | null;
  request: Run["request"] & {
    target?: { application_name: string; environment_name: string; base_url: string; preflight: { status: number; ms: number } };
    journey_snapshot?: { name: string; version: number; source: string };
    started_by?: { name: string };
  };
};

export default function RunDetail() {
  const { runId } = useParams();
  const { canWrite, isOwner } = useSession();
  const run = useApi<FullRun>(`/api/runs/${runId}`, (r) => !r || isActive(r.status));
  const done = run.data?.status === "done";
  const metrics = useApi<RunMetrics>(done ? `/api/runs/${runId}/metrics` : null);
  const briefing = useApi<Briefing>(`/api/runs/${runId}/briefing`);
  const project = useApi<Project>(run.data?.request.project_id ? `/api/projects/${run.data.request.project_id}` : null);
  const [report, setReport] = useState<string>();
  const [doing, setDoing] = useState(""); // which export button is working
  const action = useAction();
  const act = (what: string, task: () => Promise<void>, success?: string) => {
    setDoing(what);
    action.run(task, success);
  };
  const name = useNames();

  return (
    <Page
      title={run.data ? `${run.data.request.journey_snapshot?.name ?? words(run.data.request.journey)} on ${run.data.request.version}` : "Run"}
      intro={runId}
      back={{ to: "/runs", label: "Runs and reports" }}
      actions={
        run.data && (
          <>
            {canWrite && isActive(run.data.status) && !run.data.cancel_requested && (
              <Confirm
                label="Cancel run"
                question="Stop this run after the current action?"
                yes="Yes, cancel run"
                no="Keep running"
                busy={action.busy}
                onYes={() => action.run(async () => (await post(`/api/runs/${runId}/cancel`), run.reload()), "Cancelling the run")}
              />
            )}
            <Link className="button" to={`/runs/${runId}/replay`}>
              Replay
            </Link>
            {done && (
              <>
                <Link className="button primary" to={`/runs/${runId}/findings`}>
                  Review findings
                </Link>
                <Link className="button" to={`/runs/${runId}/clusters`}>
                  Common issues
                </Link>
                <Link className="button" to={`/compare?a=${runId}`}>
                  Compare
                </Link>
              </>
            )}
          </>
        )
      }
    >
      <Load from={run}>
        {(r) => {
          const waiting = r.request.personas.filter((p) => !r.summary.some((s) => s.persona === p));
          const target = r.request.target;
          const longest = Math.max(1, ...r.summary.map((s) => s.steps));
          return (
            <>
              {done && (
                <Load from={metrics} rows={1}>
                  {(m) => (
                    <div className="stats">
                      <Stat label="Journey completion" value={`${m.journey_completion_rate}%`} hint={`${m.personas} participants`} />
                      <Stat label="Findings" value={m.total_findings} to={`/runs/${runId}/findings`} />
                      <Stat label="Reviewed" value={`${m.reviewed} of ${m.total_findings}`} />
                      <Stat label="Accepted of reviewed" value={m.finding_acceptance_rate === null ? "n/a" : `${m.finding_acceptance_rate}%`} />
                    </div>
                  )}
                </Load>
              )}
              <div className="split">
              <Card title="Progress" aside={<Badge value={r.status} />}>
                <p role="status">
                  {r.status === "queued" && "Waiting for the worker. Runs execute one at a time."}
                  {r.status === "running" &&
                    (r.cancel_requested ? "Cancelling: stopping after the current action." : "Participants are using the application. This page refreshes every 2 seconds.")}
                  {r.status === "analyzing" && "Participants have finished. The model is writing the findings."}
                  {r.status === "done" && `Finished ${when(r.finished_at)}.`}
                  {r.status === "failed" && `Failed ${when(r.finished_at)}. Steps recorded before the failure are kept.`}
                  {r.status === "cancelled" && `Cancelled ${when(r.finished_at)}. Steps recorded before cancelling are kept.`}
                </p>
                {isActive(r.status) && (
                  <>
                    <progress
                      max={r.request.personas.length + 1}
                      value={r.summary.filter((s) => s.outcome).length}
                      aria-label="Participants finished"
                    />
                    <p className="muted small">
                      {r.summary.filter((s) => s.outcome).length} of {r.request.personas.length} participants finished,{" "}
                      {r.summary.reduce((n, s) => n + s.steps, 0)} steps recorded,{" "}
                      {Math.max(0, Math.round(Date.now() / 1000 - r.created_at))} s since the run was queued.
                    </p>
                  </>
                )}
                <ErrorNote message={r.error ?? undefined} />
                <ErrorNote message={action.error} />
                <dl className="facts">
                  <dt>Created</dt>
                  <dd>
                    {when(r.created_at)}
                    {r.request.started_by && ` by ${r.request.started_by.name}`}
                  </dd>
                  {isActive(r.status) && r.heartbeat_at && (
                    <>
                      <dt>Last heartbeat</dt>
                      <dd>{when(r.heartbeat_at)}</dd>
                    </>
                  )}
                  <dt>Project</dt>
                  <dd>{r.request.project_id ? <Link to={`/projects/${r.request.project_id}`}>{project.data?.name ?? r.request.project_id}</Link> : "-"}</dd>
                  <dt>Application</dt>
                  <dd>
                    {target ? (
                      <>
                        {target.application_name}, {target.environment_name} (<code>{target.base_url}</code>), version {r.request.version}. Start page
                        answered HTTP {target.preflight.status} in {target.preflight.ms} ms before the run.
                      </>
                    ) : (
                      `Built-in demo shop ${r.request.version}`
                    )}
                  </dd>
                  <dt>Journey</dt>
                  <dd>
                    {r.request.journey_snapshot?.name ?? r.request.journey}
                    {r.request.journey_snapshot?.source === "custom" && `, definition version ${r.request.journey_snapshot.version}`}
                  </dd>
                  {r.request.twins && (
                    <>
                      <dt>Behaviour history</dt>
                      <dd>{r.request.use_history ? "Accepted history offered" : "Disabled (baseline)"}</dd>
                    </>
                  )}
                </dl>
              </Card>

              {done ? (
                <AiUsage runId={runId!} />
              ) : (
                <Card title="What happens next">
                  <p>When the run finishes you can review its findings, see the problems participants share and compare it with another run.</p>
                  <p className="muted">Replay is available while the run is in progress.</p>
                </Card>
              )}
              </div>

              <Card title="Participants" className={done ? undefined : "fill"}>
                <Table label="Participants" head={["Participant", "Route", "Outcome", "Steps", "Duration", "Reason", "Evidence"]}>
                  {r.summary.map((s) => {
                    const snapshot = r.request.twin_snapshots?.[s.persona];
                    return (
                      <tr key={s.persona}>
                        <td>
                          {snapshot ? <Link to={`/twins/${s.persona}`}>{snapshot.persona.name}</Link> : name(s.persona)}
                          {snapshot && (
                            <div className="muted small">
                              version {snapshot.persona.twin.version}, {snapshot.context?.patterns.length ?? 0} history patterns
                              {snapshot.history_status === "unavailable" && " (history unavailable)"}
                            </div>
                          )}
                        </td>
                        <td>
                          <Trace steps={s.steps} max={longest} outcome={s.outcome} />
                        </td>
                        <td>{s.outcome ? <Badge value={s.outcome} /> : <Badge value="running" />}</td>
                        <td className="num">{s.steps}</td>
                        <td className="num">{s.outcome ? `${s.duration_s} s` : "-"}</td>
                        <td>{s.reason || "-"}</td>
                        <td>
                          <Link to={`/runs/${runId}/replay?persona=${s.persona}`}>Replay</Link>
                        </td>
                      </tr>
                    );
                  })}
                  {isActive(r.status) &&
                    waiting.map((p) => (
                      <tr key={p}>
                        <td>{r.request.twin_snapshots?.[p]?.persona.name ?? name(p)}</td>
                        <td />
                        <td>
                          <Badge value="queued" label="not started" />
                        </td>
                        <td colSpan={4} />
                      </tr>
                    ))}
                </Table>
                {!isActive(r.status) && r.summary.length === 0 && <Empty>No participant results were recorded.</Empty>}
              </Card>

              <Load from={briefing}>
                {(b) =>
                  b.items.length > 0 ? (
                    <Card title="Briefing given to the participants" aside={<Tag>{b.chars} characters</Tag>}>
                      <p className="muted small">
                        Built from the project's knowledge before the run started. Participants are told to check it against the current screen.
                      </p>
                      <ul className="list">
                        {b.items.map((i) => (
                          <li key={i.id}>
                            <Tag>{words(i.kind)}</Tag>
                            <Link to={i.run_id ? `/runs/${i.run_id}/findings?finding=${i.finding_id}` : `/knowledge/${i.id}`}>{i.title}</Link>
                            <span className="muted small">
                              {i.status}, {words(i.source_type)}
                            </span>
                          </li>
                        ))}
                      </ul>
                    </Card>
                  ) : null
                }
              </Load>

              {done && (
                <div className="grid fill">
                  <Card title="Report and export">
                    <div className="row">
                      <Busy busy={action.busy && doing === "view"} disabled={action.busy} aria-expanded={!!report} onClick={() => act("view", async () => setReport(report ? undefined : await getText(`/api/runs/${runId}/report`)))}>
                        {report ? "Hide report" : "View report"}
                      </Busy>
                      <Busy busy={action.busy && doing === "md"} disabled={action.busy} onClick={() => act("md", () => download(`/api/runs/${runId}/report`, `report-${runId}.md`), "Markdown report downloaded")}>
                        Download Markdown
                      </Busy>
                      <Busy busy={action.busy && doing === "pdf"} disabled={action.busy} onClick={() => act("pdf", () => download(`/api/runs/${runId}/report.pdf`, `report-${runId}.pdf`), "PDF report downloaded")}>
                        Download PDF
                      </Busy>
                      <Busy busy={action.busy && doing === "csv"} disabled={action.busy} onClick={() => act("csv", () => download(`/api/runs/${runId}/findings.csv`, `findings-${runId}.csv`), "CSV downloaded")}>
                        Download CSV
                      </Busy>
                    </div>
                    <p className="muted small">Reports include current review decisions. Exports are recorded in the activity log.</p>
                    {report && <pre className="report">{report}</pre>}
                  </Card>
                  {canWrite && <JiraExport runId={runId!} />}
                </div>
              )}
              {!isActive(r.status) && (canWrite || isOwner) && (
                <RunActions runId={runId!} done={done} reloadRun={run.reload} />
              )}
            </>
          );
        }}
      </Load>
    </Page>
  );
}

const TASKS: Record<string, string> = {
  decide: "Choosing actions",
  analyse: "Writing findings",
  verify: "Checking findings against screenshots",
  write: "Merging and grouping",
};

function AiUsage({ runId }: { runId: string }) {
  const usage = useApi<LlmUsage>(`/api/runs/${runId}/llm-usage`);
  return (
    <Load from={usage}>
      {(u) =>
        u.sessions.length === 0 ? null : (
          <Card title="AI usage">
            {u.sessions.map((s, i) => (
              <div key={i}>
                <p>
                  {s.kind === "reanalysis" ? "Findings written again: " : ""}
                  {s.spent.toLocaleString()} tokens of a {s.budget.toLocaleString()} budget ({Math.round(s.share * 100)}%) in {s.calls} calls
                  {s.failed > 0 && `, ${s.failed} failed and retried elsewhere`}
                  {s.cached > 0 && `, ${s.cached.toLocaleString()} served from the provider's prompt cache`}.
                  {(s.counters.notes_reused ?? 0) > 0 && ` ${s.counters.notes_reused} screenshots replaced by an earlier description of the same screen.`}
                  {(s.counters.images_skipped ?? 0) > 0 && ` ${s.counters.images_skipped} screenshots skipped to stay within the budget.`}
                </p>
                <Table label="Tokens by task" head={["Task", "Calls", "Tokens", "Screenshots sent"]}>
                  {Object.entries(s.by_task).map(([task, t]) => (
                    <tr key={task}>
                      <td>{TASKS[task] ?? task}</td>
                      <td className="num">
                        {t.calls}
                        {t.failed > 0 && ` (${t.failed} failed)`}
                      </td>
                      <td className="num">{t.tokens.toLocaleString()}</td>
                      <td className="num">{t.images}</td>
                    </tr>
                  ))}
                </Table>
              </div>
            ))}
          </Card>
        )
      }
    </Load>
  );
}

function JiraExport({ runId }: { runId: string }) {
  const jira = useApi<{ configured: boolean; project_key?: string }>("/api/integrations/jira");
  const report = useApi<FindingsReport>(`/api/runs/${runId}/findings?status=accepted`);
  const [picked, setPicked] = useState<string[]>([]);
  const [result, setResult] = useState<{ results: { finding_id: string; ok: boolean; key?: string; url?: string; error?: string }[] }>();
  const { busy, error, run } = useAction();
  return (
    <Card title="Export accepted findings to Jira">
      {!jira.data?.configured ? (
        <p className="muted">Jira is not connected. A workspace owner can connect it under Settings.</p>
      ) : (
        <Load from={report}>
          {(r) =>
            r.findings.length === 0 ? (
              <Empty>Accept findings first; only accepted findings can be exported.</Empty>
            ) : (
              <>
                <fieldset>
                  <legend>Accepted findings</legend>
                  {r.findings.map((f) => (
                    <label className="check" key={f.id}>
                      <input type="checkbox" checked={picked.includes(f.id)} onChange={() => setPicked((p) => (p.includes(f.id) ? p.filter((x) => x !== f.id) : [...p, f.id]))} />
                      {f.id}: {f.title}
                    </label>
                  ))}
                </fieldset>
                <Busy busy={busy} disabled={!picked.length} onClick={() => run(async () => setResult(await post(`/api/runs/${runId}/jira`, { finding_ids: picked })))}>
                  Create {picked.length} Jira {picked.length === 1 ? "issue" : "issues"} in {jira.data?.project_key}
                </Busy>
                <ErrorNote message={error} />
                {result && (
                  <ul className="list" role="status">
                    {result.results.map((x) => (
                      <li key={x.finding_id}>
                        <Badge value={x.ok ? "done" : "failed"} label={x.ok ? "created" : "failed"} /> {x.finding_id}:{" "}
                        {x.ok ? (
                          <a href={x.url} target="_blank" rel="noreferrer">
                            {x.key}
                          </a>
                        ) : (
                          x.error
                        )}
                      </li>
                    ))}
                  </ul>
                )}
              </>
            )
          }
        </Load>
      )}
    </Card>
  );
}

interface Reanalysis {
  status: "idle" | "running" | "done" | "failed";
  total_findings?: number;
  error?: string | null;
}

/** Writing the findings again from the recorded evidence, and deleting the run. */
function RunActions({ runId, done, reloadRun }: { runId: string; done: boolean; reloadRun: () => void }) {
  const { canWrite, isOwner } = useSession();
  const navigate = useNavigate();
  const again = useApi<Reanalysis>(`/api/runs/${runId}/reanalysis`, (d) => d?.status === "running");
  const { busy, error, run } = useAction();
  const running = again.data?.status === "running";
  return (
    <Card title="More">
      <div className="row">
        {done && canWrite && (
          <Confirm
            label="Analyse again"
            question="Write the findings again from the recorded evidence? The browser does not run again. Not possible once findings have been reviewed."
            yes="Yes, analyse again"
            no="Keep these findings"
            busy={busy || running}
            onYes={() =>
              run(async () => {
                await post(`/api/runs/${runId}/reanalyse`);
                again.reload();
              }, "Writing the findings again")
            }
          />
        )}
        {isOwner && (
          <Confirm
            label="Delete run"
            question="Delete this run with its screenshots, findings and reviews for good?"
            yes="Yes, delete it"
            no="Keep it"
            busy={busy}
            onYes={() =>
              run(async () => {
                await remove(`/api/runs/${runId}`);
                reloadRun();
                navigate("/runs");
              }, "Run deleted")
            }
          />
        )}
      </div>
      {running && (
        <p role="status" className="muted">
          Writing the findings again. This takes a minute or two; the page updates when it is done.
        </p>
      )}
      {again.data?.status === "done" && (
        <p role="status" className="muted">
          Analysed again: {again.data.total_findings} findings. <Link to={`/runs/${runId}/findings`}>Review them</Link>.
        </p>
      )}
      {again.data?.status === "failed" && <p className="note warn">The analysis did not finish: {again.data.error}</p>}
      <ErrorNote message={error} />
    </Card>
  );
}
