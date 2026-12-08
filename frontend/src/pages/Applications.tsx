import { useState, type FormEvent } from "react";
import { Link, useNavigate, useParams } from "react-router";
import { patch, post } from "../api";
import { useAction, useApi } from "../hooks";
import { useSession } from "../session";
import type { Application, DuplicateGroup, JourneyDef, Preflight, Project } from "../types";
import { ActionMenu, Badge, Busy, Card, Confirm, Empty, ErrorNote, Field, Load, Page, Table, Tag, when } from "../ui";
import { LatestRuns } from "./Runs";

type EnvDraft = { name: string; base_url: string; allowed_hosts: string[] };
const hostList = (text: string) => text.split(/[\s,]+/).map((h) => h.trim().toLowerCase()).filter(Boolean);

function EnvironmentsEditor({ value, onChange }: { value: EnvDraft[]; onChange: (v: EnvDraft[]) => void }) {
  const set = (i: number, key: keyof EnvDraft, text: string) => onChange(value.map((e, n) => (n === i ? { ...e, [key]: text } : e)));
  return (
    <fieldset>
      <legend>Environments</legend>
      {value.map((env, i) => (
        <div key={i} className="row">
          <input aria-label={`Environment ${i + 1} name`} placeholder="Name, e.g. Staging" required maxLength={40} value={env.name} onChange={(e) => set(i, "name", e.target.value)} />
          <input
            aria-label={`Environment ${i + 1} base URL`}
            placeholder="https://staging.example.com"
            required
            type="url"
            className="grow"
            value={env.base_url}
            onChange={(e) => set(i, "base_url", e.target.value)}
          />
          <input
            aria-label={`Environment ${i + 1}: other hosts the participant may visit`}
            placeholder="Other hosts, e.g. login.example.com"
            defaultValue={env.allowed_hosts.join(", ")}
            onChange={(e) => onChange(value.map((x, n) => (n === i ? { ...x, allowed_hosts: hostList(e.target.value) } : x)))}
          />
          {value.length > 1 && (
            <button type="button" className="link" onClick={() => onChange(value.filter((_, n) => n !== i))}>
              Remove
            </button>
          )}
        </div>
      ))}
      {value.length < 6 && (
        <button type="button" className="button" onClick={() => onChange([...value, { name: "", base_url: "", allowed_hosts: [] }])}>
          Add environment
        </button>
      )}
      <p className="muted small">
        Only http and https addresses on public networks. Do not include passwords in URLs; nothing secret is stored here.
        The participant stays on the environment's own site: if a link leads to any other host, the session ends there,
        unless you list that host above (for example a sign-in or payment domain).
      </p>
    </fieldset>
  );
}

/** Offers to group records of one website, such as those Quick start added each time before it reused them. */
function Duplicates({ onGrouped }: { onGrouped: () => void }) {
  const { canWrite } = useSession();
  const groups = useApi<DuplicateGroup[]>("/api/applications/duplicates", undefined, true);
  const action = useAction();
  if (!groups.data?.length) return null;
  return (
    <Card title="Same website, several records">
      <ul className="list">
        {groups.data.map(({ keep, others }) => (
          <li key={keep.id}>
            <strong>{keep.name}</strong> <Tag>{others.length + 1} records</Tag>
            <span className="muted small">{keep.environments.map((e) => e.base_url).join(", ")}</span>
          </li>
        ))}
      </ul>
      <p className="muted small">Grouping moves their journeys and tester notes into one application. Runs and reports are kept.</p>
      <ErrorNote message={action.error} />
      {canWrite && (
        <div className="row">
          <Confirm
            label="Group them"
            question="Group each website into one application?"
            yes="Yes, group"
            no="Not now"
            busy={action.busy}
            onYes={() =>
              action.run(async () => {
                await post("/api/applications/merge-duplicates");
                groups.reload();
                onGrouped();
              }, "Applications grouped.")
            }
          />
        </div>
      )}
    </Card>
  );
}

export function Applications() {
  const { canWrite } = useSession();
  const apps = useApi<Application[]>("/api/applications?include_archived=true");
  return (
    <Page
      title="Applications"
      intro="Web applications to test, with their environments. The built-in demo shop is always available."
      actions={
        canWrite && (
          <Link className="button primary" to="/applications/new">
            Register application
          </Link>
        )
      }
    >
      <Duplicates onGrouped={apps.reload} />
      <Card title="Registered applications">
        <Load from={apps}>
          {(rows) =>
            rows.length === 0 ? (
              <Empty title="No applications yet">
                Runs can still use the built-in demo shop.
                {canWrite && (
                  <>
                    {" "}
                    <Link to="/applications/new">Register an application</Link>
                  </>
                )}
              </Empty>
            ) : (
              <Table label="Applications" head={["Application", "Environments", "Created", <span key="a" className="visually-hidden">Actions</span>]}>
                {rows.map((a) => (
                  <tr key={a.id}>
                    <td>
                      <Link to={`/applications/${a.id}`}>{a.name}</Link> {a.archived && <Tag>archived</Tag>}
                    </td>
                    <td>{a.environments.map((e) => e.name).join(", ")}</td>
                    <td className="muted">{when(a.created_at)}</td>
                    <td className="actions">
                      <ActionMenu
                        label={`Actions for ${a.name}`}
                        items={[
                          { label: "Open application", to: `/applications/${a.id}` },
                          ...(canWrite ? [{ label: "Add a journey", to: `/journeys/new?application=${a.id}` }] : []),
                          ...(canWrite && !a.archived ? [{ label: "Start test run", to: `/runs/new?application=${a.id}` }] : []),
                        ]}
                      />
                    </td>
                  </tr>
                ))}
              </Table>
            )
          }
        </Load>
      </Card>
      <LatestRuns />
    </Page>
  );
}

export function NewApplication() {
  const { canWrite } = useSession();
  const projects = useApi<Project[]>("/api/projects");
  const [name, setName] = useState("");
  const [project, setProject] = useState("");
  const [envs, setEnvs] = useState<EnvDraft[]>([{ name: "Staging", base_url: "", allowed_hosts: [] }]);
  const { busy, error, run } = useAction();
  const navigate = useNavigate();
  const create = (e: FormEvent) => {
    e.preventDefault();
    run(async () => {
      const app = await post<Application>("/api/applications", { name, project_id: project || null, environments: envs });
      navigate(`/applications/${app.id}`);
    });
  };
  return (
    <Page
      title="Register application"
      back={{ to: "/applications", label: "Applications" }}
      intro="Add a web application and the environments it can be tested in."
    >
      {canWrite ? (
        <Card title="Application details">
          <form className="form" onSubmit={create}>
            <Field label="Name">
              <input required maxLength={80} value={name} onChange={(e) => setName(e.target.value)} />
            </Field>
            <Field label="Project (optional)">
              <select value={project} onChange={(e) => setProject(e.target.value)}>
                <option value="">None</option>
                {projects.data?.map((p) => (
                  <option key={p.id} value={p.id}>
                    {p.name}
                  </option>
                ))}
              </select>
            </Field>
            <EnvironmentsEditor value={envs} onChange={setEnvs} />
            <ErrorNote message={error} />
            <Busy className="button primary" busy={busy}>
              Register application
            </Busy>
          </form>
        </Card>
      ) : (
        <Empty title="Read-only access">Viewers cannot register applications. Ask a workspace owner for the member role.</Empty>
      )}
    </Page>
  );
}

export function ApplicationDetail() {
  const { appId } = useParams();
  const { canWrite } = useSession();
  const app = useApi<Application>(`/api/applications/${appId}`, undefined, true);
  const journeys = useApi<JourneyDef[]>(`/api/journeys?application_id=${appId}&include_inactive=true`);
  const [checks, setChecks] = useState<Record<string, Preflight>>({});
  const [envs, setEnvs] = useState<EnvDraft[] | null>(null);
  const action = useAction();

  return (
    <Page
      title={app.data?.name ?? "Application"}
      back={{ to: "/applications", label: "Applications" }}
      actions={
        canWrite && (
          <>
            <Link className="button" to={`/journeys/new?application=${appId}`}>
              Add journey
            </Link>
            <Link className="button primary" to={`/runs/new?application=${appId}`}>
              Start test run
            </Link>
          </>
        )
      }
    >
      <Load from={app}>
        {(a) => (
          <>
            {a.merged_into ? (
              <p className="note warn">
                This record was grouped with another one for the same website. <Link to={`/applications/${a.merged_into}`}>Open that application</Link>.
              </p>
            ) : (
              a.archived && <p className="note warn">This application is archived; it cannot be tested until restored.</p>
            )}
            <Card title="Environments">
              <Table label="Environments" head={["Environment", "Base URL", "Reachability"]}>
                {a.environments.map((e) => (
                  <tr key={e.id}>
                    <td>{e.name}</td>
                    <td>
                      <code>{e.base_url}</code>
                      {e.allowed_hosts && e.allowed_hosts.length > 0 && <span className="muted small"> (also allowed: {e.allowed_hosts.join(", ")})</span>}
                    </td>
                    <td>
                      <button
                        className="button"
                        disabled={action.busy}
                        onClick={() => action.run(async () => {
                          const result = await post<Preflight>(`/api/applications/${a.id}/environments/${e.id}/check`);
                          setChecks((c) => ({ ...c, [e.id]: result }));
                        })}
                      >
                        Check now
                      </button>{" "}
                      {checks[e.id] && (
                        <span role="status">
                          <Badge value={checks[e.id].ok ? "done" : "failed"} label={checks[e.id].ok ? `reachable, HTTP ${checks[e.id].status}, ${checks[e.id].ms} ms` : "not reachable"} />{" "}
                          {checks[e.id].reason}
                        </span>
                      )}
                    </td>
                  </tr>
                ))}
              </Table>
              <p className="muted small">Every run repeats this check first, so an unreachable site is reported instead of being counted as a UX problem.</p>
              {canWrite && (
                <>
                  {envs ? (
                    <form
                      className="form"
                      onSubmit={(e) => {
                        e.preventDefault();
                        action.run(async () => {
                          await patch(`/api/applications/${a.id}`, { environments: envs });
                          setEnvs(null);
                          app.reload();
                        });
                      }}
                    >
                      <EnvironmentsEditor value={envs} onChange={setEnvs} />
                      <div className="row">
                        <Busy className="button primary" busy={action.busy}>
                          Save environments
                        </Busy>
                        <button type="button" className="button" onClick={() => setEnvs(null)}>
                          Cancel
                        </button>
                      </div>
                    </form>
                  ) : (
                    <div className="row">
                      <button className="button" onClick={() => setEnvs(a.environments.map(({ name, base_url, allowed_hosts }) => ({ name, base_url, allowed_hosts: allowed_hosts ?? [] })))}>
                        Edit environments
                      </button>
                      <button
                        className="button"
                        disabled={action.busy}
                        onClick={() => action.run(async () => {
                          await patch(`/api/applications/${a.id}`, { archived: !a.archived });
                          app.reload();
                        })}
                      >
                        {a.archived ? "Restore application" : "Archive application"}
                      </button>
                    </div>
                  )}
                </>
              )}
              <ErrorNote message={action.error} />
            </Card>
            <Card title="Journeys for this application">
              <Load from={journeys}>
                {(rows) =>
                  rows.length === 0 ? (
                    <Empty title="No journeys yet">Add one to describe what participants should achieve.</Empty>
                  ) : (
                    <ul className="list">
                      {rows.map((j) => (
                        <li key={j.id}>
                          <Link to={`/journeys/${j.id}`}>{j.name}</Link> <Tag>version {j.version}</Tag>
                          {!j.active && <Tag>inactive</Tag>}
                          <span className="muted small">{j.goal}</span>
                        </li>
                      ))}
                    </ul>
                  )
                }
              </Load>
            </Card>
            <LatestRuns
              title="Latest runs of these journeys"
              only={(r) => !!journeys.data?.some((j) => j.id === r.request.journey)}
            />
          </>
        )}
      </Load>
    </Page>
  );
}
