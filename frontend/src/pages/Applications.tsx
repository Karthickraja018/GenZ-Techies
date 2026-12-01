import { useState, type FormEvent } from "react";
import { Link, useNavigate, useParams } from "react-router";
import { patch, post } from "../api";
import { useAction, useApi } from "../hooks";
import { useSession } from "../session";
import type { Application, Environment, JourneyDef, Preflight, Project } from "../types";
import { Badge, Busy, Card, Empty, ErrorNote, Field, Load, Page, Table, Tag, when } from "../ui";
import { LatestRuns } from "./Runs";

type EnvDraft = Pick<Environment, "name" | "base_url">;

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
          {value.length > 1 && (
            <button type="button" className="link" onClick={() => onChange(value.filter((_, n) => n !== i))}>
              Remove
            </button>
          )}
        </div>
      ))}
      {value.length < 6 && (
        <button type="button" className="button" onClick={() => onChange([...value, { name: "", base_url: "" }])}>
          Add environment
        </button>
      )}
      <p className="muted small">
        Only http and https addresses on public networks. Do not include passwords in URLs; nothing secret is stored here.
      </p>
    </fieldset>
  );
}

export function Applications() {
  const { canWrite } = useSession();
  const apps = useApi<Application[]>("/api/applications?include_archived=true");
  const projects = useApi<Project[]>("/api/projects");
  const [name, setName] = useState("");
  const [project, setProject] = useState("");
  const [envs, setEnvs] = useState<EnvDraft[]>([{ name: "Staging", base_url: "" }]);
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
    <Page title="Applications" intro="Web applications to test, with their environments. The built-in demo shop is always available.">
      <div className={canWrite ? "split" : "stack"}>
        <Card title="Registered applications" className="fill">
          <Load from={apps}>
            {(rows) =>
              rows.length === 0 ? (
                <Empty>No applications yet. Runs can still use the built-in demo shop.</Empty>
              ) : (
                <Table label="Applications" head={["Application", "Environments", "Created"]}>
                  {rows.map((a) => (
                    <tr key={a.id}>
                      <td>
                        <Link to={`/applications/${a.id}`}>{a.name}</Link> {a.archived && <Tag>archived</Tag>}
                      </td>
                      <td>{a.environments.map((e) => e.name).join(", ")}</td>
                      <td>{when(a.created_at)}</td>
                    </tr>
                  ))}
                </Table>
              )
            }
          </Load>
        </Card>
        {canWrite && (
          <Card title="Register an application">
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
        )}
      </div>
      <LatestRuns />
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
            {a.archived && <p className="note warn">This application is archived; it cannot be tested until restored.</p>}
            <Card title="Environments">
              <Table label="Environments" head={["Environment", "Base URL", "Reachability"]}>
                {a.environments.map((e) => (
                  <tr key={e.id}>
                    <td>{e.name}</td>
                    <td>
                      <code>{e.base_url}</code>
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
                      <button className="button" onClick={() => setEnvs(a.environments.map(({ name, base_url }) => ({ name, base_url })))}>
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
                    <Empty>No journeys yet. Add one to describe what participants should achieve.</Empty>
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
