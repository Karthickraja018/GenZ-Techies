import { useState } from "react";
import { Link, useParams, useSearchParams } from "react-router";
import { asset, post } from "../api";
import { useSession } from "../session";
import { useAction, useApi } from "../hooks";
import type { Observation, Proposal, Twin, TwinMetricRow, TwinProfile, TwinVersion } from "../types";
import { Badge, Card, Empty, ErrorNote, Load, Page, percent, Screenshot, Table, Tabs, Tag, when, words } from "../ui";
import { LatestRuns } from "./Runs";

const TABS = ["profile", "observations", "metrics", "evolution", "versions"] as const;

export default function TwinDetail() {
  const { twinId } = useParams();
  const [params, setParams] = useSearchParams();
  const tab = TABS.find((t) => t === params.get("tab")) ?? "profile";
  const twin = useApi<Twin & { active?: boolean }>(`/api/twins/${twinId}`);
  const { canWrite } = useSession();
  const archive = useAction();

  return (
    <Page
      title={twin.data?.profile.name ?? "Digital twin"}
      back={{ to: "/twins", label: "Digital twins" }}
      intro={twin.data && `${twin.data.id}, version ${twin.data.current_version}, ${twin.data.source}`}
      actions={
        <>
          {canWrite && (
            <>
              <Link className="button" to={`/twins/new?from=${twinId}`}>
                Duplicate
              </Link>
              <button
                className="button"
                disabled={archive.busy}
                onClick={() => archive.run(async () => {
                  await post(`/api/twins/${twinId}/status`, { active: twin.data?.active === false });
                  twin.reload();
                })}
              >
                {twin.data?.active === false ? "Activate" : "Archive"}
              </button>
              <Link className="button primary" to={`/twins/${twinId}/edit`}>
                Edit (new version)
              </Link>
            </>
          )}
        </>
      }
    >
      <Tabs
        label="Twin sections"
        value={tab}
        onChange={(t) => setParams({ tab: t }, { replace: true })}
        items={TABS.map((t) => [t, t[0].toUpperCase() + t.slice(1)] as const)}
      />
      <ErrorNote message={archive.error} />
      {twin.data?.active === false && (
        <p className="note warn">Archived: this twin cannot be chosen for new runs. Its history and earlier runs stay readable.</p>
      )}
      <Load from={twin}>
        {(t) =>
          tab === "profile" ? (
            <Profile profile={t.profile} />
          ) : tab === "observations" ? (
            <Observations twinId={t.id} focus={params.get("obs")} />
          ) : tab === "metrics" ? (
            <Metrics twinId={t.id} />
          ) : tab === "evolution" ? (
            <Evolution twinId={t.id} onChange={twin.reload} />
          ) : (
            <Versions twinId={t.id} />
          )
        }
      </Load>
      <LatestRuns title="Latest runs with this twin" only={(r) => r.request.personas.includes(twinId!)} />
    </Page>
  );
}

const label = (text: string) => text[0].toUpperCase() + text.slice(1);

/** The profile in the groups a person editing it thinks in: goals, abilities, tendencies, and how it browses. */
function ProfileGroups({ profile: p }: { profile: TwinProfile }) {
  const needs = p.abilities.accessibility_needs;
  return (
    <>
      {p.description && <p className="profile-lead">{p.description}</p>}
      <div className="profile-grid">
        <div className="profile-group">
          <h3>Goals</h3>
          <dl className="facts">
            <dt>Experience</dt>
            <dd>{label(p.experience_level)}</dd>
            <dt>Primary goal</dt>
            <dd>{p.goals.primary}</dd>
            <dt>Secondary goals</dt>
            <dd>{p.goals.secondary.join("; ") || "-"}</dd>
          </dl>
        </div>
        <div className="profile-group">
          <h3>Abilities</h3>
          <dl className="facts">
            <dt>Technical literacy</dt>
            <dd>{label(p.abilities.technical_literacy)}</dd>
            <dt>Reading ability</dt>
            <dd>{label(p.abilities.reading_ability)}</dd>
            <dt>Accessibility needs</dt>
            <dd>{needs.length ? needs.join("; ") : "-"}</dd>
          </dl>
        </div>
        <div className="profile-group">
          <h3>Tendencies</h3>
          <dl className="facts">
            <dt>Exploration</dt>
            <dd>{label(p.tendencies.exploration)}</dd>
            <dt>Reading</dt>
            <dd>{label(p.tendencies.reading)}</dd>
            <dt>Error recovery</dt>
            <dd>{label(p.tendencies.error_recovery)}</dd>
            <dt>Patience</dt>
            <dd>
              <span className="gauge" aria-hidden="true">
                <i style={{ width: `${p.tendencies.patience}%` }} />
              </span>
              <span className="num">{p.tendencies.patience} of 100</span>
            </dd>
          </dl>
        </div>
        <div className="profile-group">
          <h3>Browser and limits</h3>
          <dl className="facts">
            <dt>Viewport</dt>
            <dd className="num">
              {p.browser.viewport.width} x {p.browser.viewport.height}, zoom {Math.round(p.browser.zoom * 100)}%
            </dd>
            <dt>Keyboard only</dt>
            <dd>{p.browser.keyboard_only ? "Yes" : "No"}</dd>
            <dt>Limits</dt>
            <dd>
              {p.limits.max_steps} steps, same action {p.limits.max_same_action} times
            </dd>
          </dl>
        </div>
      </div>
    </>
  );
}

function Profile({ profile }: { profile: TwinProfile }) {
  return (
    <Card title="Current profile">
      <ProfileGroups profile={profile} />
    </Card>
  );
}

function Observations({ twinId, focus }: { twinId: string; focus: string | null }) {
  const [status, setStatus] = useState(focus ? "" : "pending");
  const rows = useApi<Observation[]>(`/api/twins/${twinId}/history${status ? `?status=${status}` : ""}`);
  return (
    <>
      <p className="muted">
        "Measured" comes directly from recorded browser events. "Inferred" is a pattern a rule derived from them. Only accepted
        observations from LLM runs reach later runs.
      </p>
      <div className="filters">
        <label>
          Status{" "}
          <select value={status} onChange={(e) => setStatus(e.target.value)}>
            <option value="">All</option>
            <option value="pending">Pending</option>
            <option value="accepted">Accepted</option>
            <option value="rejected">Rejected</option>
          </select>
        </label>
      </div>
      <Load from={rows}>
        {(all) => {
          const shown = focus ? all.filter((o) => o.id === focus) : all.slice(0, 100);
          if (!shown.length) return <Empty>No observations here. Run this twin to record some.</Empty>;
          return (
            <>
              {focus && (
                <p>
                  Showing one observation. <Link to={`/twins/${twinId}?tab=observations&obs=`}>Show all</Link>
                </p>
              )}
              <div className="grid">
                {shown.map((o) => (
                  <ObservationCard key={o.id} observation={o} open={!!focus} onChange={rows.reload} />
                ))}
              </div>
              {all.length > shown.length && !focus && <p className="muted">Showing the 100 newest of {all.length}.</p>}
            </>
          );
        }}
      </Load>
    </>
  );
}

function ObservationCard({ observation: o, open, onChange }: { observation: Observation; open: boolean; onChange: () => void }) {
  const [reason, setReason] = useState("");
  const { busy, error, run, setError } = useAction();
  const decide = (decision: "accepted" | "rejected") => {
    if (decision === "rejected" && !reason.trim()) {
      setError("Say what is wrong with this observation before rejecting it.");
      return;
    }
    run(async () => {
      await post(`/api/twins/${o.twin_id}/observations/${o.id}/validate`, {
        decision,
        reason: reason.trim(),
      });
      setReason("");
      onChange();
    });
  };
  return (
    <Card
      title={`${words(o.pattern)} on ${o.page}${o.element ? `: "${o.element}"` : ""}`}
      aside={<Badge value={o.validation_status} />}
    >
      <p className="row">
        <Tag>{o.kind}</Tag>
        <Tag>rule rating {o.confidence}</Tag>
        <span className="muted small">
          <Link to={`/runs/${o.run_id}/replay?persona=${o.twin_id}&step=${o.step_ids[0]}`}>
            {o.journey} {o.shop_version}, step {o.step_ids.join(", ")}
          </Link>{" "}
          ({when(o.created_at)}, twin version {o.twin_version})
        </span>
      </p>
      <details open={open}>
        <summary>Evidence and history</summary>
        <dl className="facts">
          {Object.entries(o.measurement).map(([k, v]) => (
            <div className="contents" key={k}>
              <dt>{words(k)}</dt>
              <dd>{Array.isArray(v) ? v.join(" | ") : String(v)}</dd>
            </div>
          ))}
        </dl>
        <div className="shots">
          {o.evidence_urls.map((url, i) => (
            <figure key={url}>
              <Screenshot src={asset(url)} alt={`Evidence ${i + 1}`} />
            </figure>
          ))}
        </div>
        <ul className="list">
          {o.reviews.map((r, i) => (
            <li key={i}>
              <span className="muted small nowrap">{when(r.at)}</span>
              <span>
                {r.reviewer} set <strong>{r.decision}</strong>
                {r.reason && `: ${r.reason}`}
              </span>
            </li>
          ))}
        </ul>
      </details>
      <div className="review">
        <input
          aria-label="Reason"
          placeholder="Reason (required to reject)"
          maxLength={1000}
          value={reason}
          onChange={(e) => setReason(e.target.value)}
        />
        <button className="button primary" disabled={busy} onClick={() => decide("accepted")}>
          Accept
        </button>
        <button className="button" disabled={busy} onClick={() => decide("rejected")}>
          Reject
        </button>
      </div>
      <ErrorNote message={error} />
    </Card>
  );
}

function Metrics({ twinId }: { twinId: string }) {
  const rows = useApi<TwinMetricRow[]>(`/api/twins/${twinId}/metrics`);
  const ratio = (v: unknown) => percent(v as number | null);
  return (
    <Card title="Behaviour per run">
      <Load from={rows}>
        {(all) =>
          all.length === 0 ? (
            <Empty>No metrics yet.</Empty>
          ) : (
            <>
              <Table
                label="Metrics per run"
                head={["Run", "Outcome", "Actions", "Retries", "Repeats", "Exploration", "Recovery", "Efficiency"]}
              >
                {all.map((r) => (
                  <tr key={r.run_id}>
                    <td>
                      <Link to={`/runs/${r.run_id}`}>
                        {r.journey} {r.shop_version}
                      </Link>
                      <div className="muted small">
                        {when(r.created_at)}, v{r.twin_version}
                        {r.history_used && ", with history"}
                      </div>
                    </td>
                    <td>
                      <Badge value={r.metrics.outcome} />
                    </td>
                    <td className="num">{(r.metrics.interaction_count as number | null) ?? "n/a"}</td>
                    <td className="num">{ratio(r.metrics.retry_frequency)}</td>
                    <td className="num">{ratio(r.metrics.repeated_action_ratio)}</td>
                    <td className="num">{ratio(r.metrics.exploration_ratio)}</td>
                    <td className="num">{ratio(r.metrics.recovery_rate)}</td>
                    <td className="num">{ratio(r.metrics.task_efficiency)}</td>
                  </tr>
                ))}
              </Table>
              <p className="muted small">
                "n/a" means not measurable, not zero. Compare rows only for the same journey and version. Hesitation is not
                measured because timing data is not reliable.
              </p>
            </>
          )
        }
      </Load>
    </Card>
  );
}

function Evolution({ twinId, onChange }: { twinId: string; onChange: () => void }) {
  const rows = useApi<Proposal[]>(`/api/twins/${twinId}/proposals`);
  return (
    <>
      <p className="muted">
        A change is proposed only from accepted observations in at least 2 LLM runs. Nothing changes until you approve it.
      </p>
      <Load from={rows}>
        {(all) =>
          all.length === 0 ? (
            <Empty>No proposals yet.</Empty>
          ) : (
            <>
              {all.map((p) => (
                <ProposalCard
                  key={p.id}
                  twinId={twinId}
                  proposal={p}
                  onChange={() => {
                    rows.reload();
                    onChange();
                  }}
                />
              ))}
            </>
          )
        }
      </Load>
    </>
  );
}

function ProposalCard({ twinId, proposal: p, onChange }: { twinId: string; proposal: Proposal; onChange: () => void }) {
  const [reason, setReason] = useState("");
  const { busy, error, run } = useAction();
  const decide = (decision: "approved" | "rejected") =>
    run(async () => {
      await post(`/api/twins/${twinId}/proposals/${p.id}/decision`, { decision, reason: reason.trim() });
      onChange();
    });
  return (
    <Card title={`${words(p.trait)}: ${p.current} → ${p.proposed}`} aside={<Badge value={p.status} />}>
      <p>{p.explanation}</p>
      <p className="muted small">
        {p.observation_ids.length} observations from {p.runs} runs, rule rating {p.confidence}, based on version {p.base_version}.
      </p>
      <p className="row small">
        {p.observation_ids.map((id, i) => (
          <Link key={id} to={`/twins/${twinId}?tab=observations&obs=${id}`}>
            Evidence {i + 1}
          </Link>
        ))}
      </p>
      {p.status === "pending" ? (
        <>
          <div className="review">
            <input aria-label="Reason" placeholder="Reason (required)" value={reason} maxLength={1000} onChange={(e) => setReason(e.target.value)} />
            <button className="button primary" disabled={busy || !reason.trim()} onClick={() => decide("approved")}>
              Approve new version
            </button>
            <button className="button" disabled={busy || !reason.trim()} onClick={() => decide("rejected")}>
              Reject
            </button>
          </div>
          <ErrorNote message={error} />
        </>
      ) : (
        <p>
          {p.reviewer} {p.status} it on {when(p.decided_at)}: {p.reason}
          {p.new_version && ` (version ${p.new_version})`}
        </p>
      )}
    </Card>
  );
}

function Versions({ twinId }: { twinId: string }) {
  const rows = useApi<TwinVersion[]>(`/api/twins/${twinId}/versions`);
  return (
    <Load from={rows}>
      {(all) => (
        <>
          {[...all].reverse().map((v) => (
            <Card key={v.version} title={`Version ${v.version}`} aside={<span className="muted small">{when(v.created_at)}</span>}>
              <p>{v.change_reason}</p>
              <details>
                <summary>Profile in this version</summary>
                <ProfileGroups profile={v.profile} />
              </details>
            </Card>
          ))}
        </>
      )}
    </Load>
  );
}
