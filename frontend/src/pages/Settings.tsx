import { useState, type FormEvent } from "react";
import { API_BASE, asset, patch, post, put, remove } from "../api";
import { useAction, useApi } from "../hooks";
import { useSession } from "../session";
import type { Status } from "../types";
import { Badge, Busy, Card, Confirm, ErrorNote, Field, Load, Page, Table, when } from "../ui";

interface Workspace {
  id: string;
  name: string;
  role: string;
  members: { user_id: string; name: string; email: string; role: string; joined_at: number }[];
  invites: { role: string; expires_at: number; created_by: string }[];
}

interface Jira {
  configured: boolean;
  base_url?: string;
  email?: string;
  project_key?: string;
  issue_type?: string;
  token?: string;
  updated_by?: string;
  updated_at?: number;
}

export default function Settings() {
  return (
    <Page title="Settings">
      <div className="grid">
        <Profile />
        <WorkspaceCard />
      </div>
      <div className="grid">
        <JiraCard />
        <ServerStatus />
      </div>
    </Page>
  );
}

function Profile() {
  const { me, refresh } = useSession();
  const [name, setName] = useState(me?.user.name ?? "");
  const [current, setCurrent] = useState("");
  const [next, setNext] = useState("");
  const [saved, setSaved] = useState("");
  const { busy, error, run } = useAction();
  const save = (e: FormEvent) => {
    e.preventDefault();
    run(async () => {
      await patch("/api/auth/me", { name, ...(next ? { new_password: next, current_password: current } : {}) });
      setSaved(next ? "Profile and password saved." : "Profile saved.");
      setCurrent("");
      setNext("");
      await refresh();
    });
  };
  return (
    <Card title="Your profile">
      <p className="muted">{me?.user.email}</p>
      <form className="form" onSubmit={save} onChange={() => setSaved("")}>
        <Field label="Display name" hint="Shown on your reviews and in the activity log.">
          <input required maxLength={60} value={name} onChange={(e) => setName(e.target.value)} />
        </Field>
        <Field label="Current password" hint="Only needed to change your password.">
          <input type="password" autoComplete="current-password" value={current} onChange={(e) => setCurrent(e.target.value)} />
        </Field>
        <Field label="New password">
          <input type="password" minLength={8} autoComplete="new-password" value={next} onChange={(e) => setNext(e.target.value)} />
        </Field>
        <ErrorNote message={error} />
        <Busy className="button primary" busy={busy}>
          Save profile
        </Busy>
        {saved && (
          <p className="note ok" role="status">
            {saved}
          </p>
        )}
      </form>
    </Card>
  );
}

function WorkspaceCard() {
  const { me, isOwner, refresh, switchTo } = useSession();
  const ws = useApi<Workspace>("/api/workspaces/current", undefined, true);
  const [name, setName] = useState("");
  const [role, setRole] = useState("member");
  const [code, setCode] = useState("");
  const [join, setJoin] = useState("");
  const [newWs, setNewWs] = useState("");
  const action = useAction();
  const reload = async () => {
    ws.reload();
    await refresh();
  };
  return (
    <Card title="Workspace">
      <Load from={ws}>
        {(w) => (
          <>
            <p>
              <strong>{w.name}</strong> <Badge value="done" label={`you are ${w.role}`} />
            </p>
            {isOwner && (
              <form
                className="row"
                onSubmit={(e) => {
                  e.preventDefault();
                  action.run(async () => {
                    await patch("/api/workspaces/current", { name });
                    setName("");
                    await reload();
                  });
                }}
              >
                <input aria-label="New workspace name" placeholder="Rename workspace…" autoComplete="off" maxLength={80} value={name} onChange={(e) => setName(e.target.value)} />
                <button className="button" disabled={!name.trim() || action.busy}>
                  Rename
                </button>
              </form>
            )}
            <h3>Members</h3>
            <Table label="Members" head={["Name", "Email", "Role", ""]}>
              {w.members.map((m) => (
                <tr key={m.user_id}>
                  <td>{m.name}</td>
                  <td>{m.email}</td>
                  <td>
                    {isOwner && m.user_id !== me?.user.id ? (
                      <select
                        aria-label={`Role of ${m.name}`}
                        value={m.role}
                        onChange={(e) => action.run(async () => {
                          await patch(`/api/workspaces/current/members/${m.user_id}`, { role: e.target.value });
                          await reload();
                        })}
                      >
                        <option>owner</option>
                        <option>member</option>
                        <option>viewer</option>
                      </select>
                    ) : (
                      m.role
                    )}
                  </td>
                  <td>
                    {isOwner && m.user_id !== me?.user.id && (
                      <Confirm
                        className="link danger"
                        label="Remove"
                        question={`Remove ${m.name} from this workspace?`}
                        yes="Yes, remove"
                        no="Keep"
                        busy={action.busy}
                        onYes={() => action.run(async () => {
                          await remove(`/api/workspaces/current/members/${m.user_id}`);
                          await reload();
                        }, `${m.name} was removed`)}
                      />
                    )}
                  </td>
                </tr>
              ))}
            </Table>
            {isOwner && (
              <>
                <h3>Invite someone</h3>
                <div className="row">
                  <label htmlFor="invite-role">Role</label>
                  <select id="invite-role" value={role} onChange={(e) => setRole(e.target.value)}>
                      <option value="member">member (can test and review)</option>
                      <option value="viewer">viewer (read only)</option>
                      <option value="owner">owner (also settings)</option>
                  </select>
                  <Busy
                    busy={action.busy}
                    onClick={() => action.run(async () => {
                      setCode((await post<{ code: string }>("/api/workspaces/current/invites", { role })).code);
                      ws.reload();
                    })}
                  >
                    Create invitation code
                  </Busy>
                </div>
                {code && (
                  <p className="note ok" role="status">
                    Give this code to the person; it is shown only once, works once, and expires in 7 days:{" "}
                    <code>{code}</code>
                  </p>
                )}
                {w.invites.length > 0 && (
                  <p className="muted small">
                    {w.invites.length} unused {w.invites.length === 1 ? "invitation" : "invitations"}.
                  </p>
                )}
              </>
            )}
          </>
        )}
      </Load>
      <h3>Other workspaces</h3>
      <form
        className="row"
        onSubmit={(e) => {
          e.preventDefault();
          action.run(async () => {
            const joined = await post<{ id: string }>(`/api/workspaces/join?code=${encodeURIComponent(join.trim())}`);
            switchTo(joined.id);
          });
        }}
      >
        <input aria-label="Invitation code to join a workspace" placeholder="Invitation code…" autoComplete="off" spellCheck={false} value={join} onChange={(e) => setJoin(e.target.value)} />
        <button className="button" disabled={!join.trim() || action.busy}>
          Join
        </button>
      </form>
      <form
        className="row"
        onSubmit={(e) => {
          e.preventDefault();
          action.run(async () => switchTo((await post<{ id: string }>("/api/workspaces", { name: newWs })).id));
        }}
      >
        <input aria-label="Name of a new workspace" placeholder="New workspace name…" autoComplete="off" maxLength={80} value={newWs} onChange={(e) => setNewWs(e.target.value)} />
        <button className="button" disabled={!newWs.trim() || action.busy}>
          Create workspace
        </button>
      </form>
      <ErrorNote message={action.error} />
    </Card>
  );
}

function JiraCard() {
  const { isOwner } = useSession();
  const jira = useApi<Jira>("/api/integrations/jira");
  const [form, setForm] = useState({ base_url: "", email: "", project_key: "", issue_type: "Bug", api_token: "" });
  const [saved, setSaved] = useState(false);
  const { busy, error, run } = useAction();
  const set = (key: keyof typeof form) => (e: { target: { value: string } }) => setForm({ ...form, [key]: e.target.value });
  return (
    <Card title="Jira integration">
      <Load from={jira}>
        {(j) => (
          <>
            <p>
              {j.configured ? (
                <>
                  <Badge value="done" label="connected" /> {j.base_url}, project {j.project_key}, token {j.token}, saved by{" "}
                  {j.updated_by} on {when(j.updated_at)}.
                </>
              ) : (
                "Not connected. Accepted findings can be exported once an owner connects Jira."
              )}
            </p>
            {isOwner ? (
              <form
                className="form"
                onSubmit={(e) => {
                  e.preventDefault();
                  run(async () => {
                    await put("/api/integrations/jira", {
                      base_url: form.base_url || j.base_url,
                      email: form.email || j.email,
                      project_key: form.project_key || j.project_key,
                      issue_type: form.issue_type,
                      api_token: form.api_token || null,
                    });
                    setSaved(true);
                    setForm({ ...form, api_token: "" });
                    jira.reload();
                  });
                }}
              >
                <Field label="Jira site URL" hint="For example https://your-team.atlassian.net">
                  <input type="url" required value={form.base_url || j.base_url || ""} onChange={set("base_url")} />
                </Field>
                <Field label="Account email">
                  <input type="email" required spellCheck={false} value={form.email || j.email || ""} onChange={set("email")} />
                </Field>
                <Field label="Project key">
                  <input required pattern="[A-Z][A-Z0-9_]{1,19}" value={form.project_key || j.project_key || ""} onChange={set("project_key")} />
                </Field>
                <Field label="Issue type">
                  <input required value={form.issue_type} onChange={set("issue_type")} />
                </Field>
                <Field label="API token" hint={j.configured ? "Leave empty to keep the stored token." : "Stored encrypted on the server; never shown again."}>
                  <input type="password" autoComplete="off" required={!j.configured} value={form.api_token} onChange={set("api_token")} />
                </Field>
                <ErrorNote message={error} />
                <Busy className="button primary" busy={busy}>
                  Save Jira settings
                </Busy>
                {saved && (
                  <p className="note ok" role="status">
                    Saved.
                  </p>
                )}
              </form>
            ) : (
              <p className="muted">Only a workspace owner can change these settings.</p>
            )}
          </>
        )}
      </Load>
    </Card>
  );
}

function ServerStatus() {
  const status = useApi<Status & Record<string, any>>("/api/status");
  return (
    <Card title="Server status" aside={<button className="button" onClick={status.reload}>Refresh</button>}>
      <Load from={status}>
        {(s) => (
          <dl className="facts">
            <dt>Backend</dt>
            <dd>{API_BASE || "same origin (development proxy)"}</dd>
            <dt>Storage</dt>
            <dd>
              {s.store === "SupabaseStore" ? "Supabase" : "Local files on the server"}{" "}
              <Badge value={s.store_health.ok ? "done" : "failed"} label={s.store_health.ok ? "healthy" : "unavailable"} />
            </dd>
            <dt>Run worker</dt>
            <dd>
              {s.worker_enabled ? "on" : "off in this process"}
              {s.worker_last_poll_s !== null && `, last checked the queue ${s.worker_last_poll_s} s ago`}
            </dd>
            <dt>LLM models</dt>
            <dd>
              {s.llm_lanes.length
                ? s.llm_lanes.map((l: { model: string; rpm: number }) => `${l.model} (${l.rpm} requests/min)`).join(", ")
                : "none configured: only mock runs are possible"}
            </dd>
            <dt>Execution limits</dt>
            <dd>
              {s.limits.max_steps} steps at most, {s.limits.step_timeout_ms / 1000} s per action, {s.limits.persona_timeout_s} s per
              participant, {s.limits.concurrent_participants} participant at a time, {s.max_active_runs} queued runs. Feedback is
              awaited for {s.limits.feedback_window_ms} ms after each click.
            </dd>
            <dt>Browser settings</dt>
            <dd>
              Viewport {s.browser.viewport_width.join("-")} x {s.browser.viewport_height.join("-")} px, zoom {s.browser.zoom.join("-")},
              keyboard-only. Not simulated: {s.browser.unsupported.join(", ")}.
            </dd>
            <dt>External sites</dt>
            <dd>
              {s.external_targets.private_addresses_allowed
                ? "Private and local addresses are allowed (development setting)."
                : "Only public addresses can be tested; private networks are blocked."}
            </dd>
            <dt>Secret key</dt>
            <dd>{s.secret_key_configured ? "configured" : "not set: links expire on restart and Jira cannot be connected"}</dd>
            <dt>Demo shop</dt>
            <dd className="row">
              {s.shop_versions.map((v: string) => (
                <a key={v} href={asset(`/shop/${v}/index.html`)} target="_blank" rel="noreferrer">
                  Open {v}
                </a>
              ))}
            </dd>
          </dl>
        )}
      </Load>
      <p className="muted small">API keys and connection strings are never sent to the browser.</p>
    </Card>
  );
}
