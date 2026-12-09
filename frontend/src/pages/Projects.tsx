import { Notifications } from "../components/Notifications";
import { useState, type FormEvent } from "react";
import { Link, useNavigate, useParams } from "react-router";
import { patch, post } from "../api";
import { useAction, useApi } from "../hooks";
import { useSession } from "../session";
import type { Project, RunListItem } from "../types";
import { ActionMenu, Busy, Card, Empty, ErrorNote, Field, isActive, Load, Page, Stat, Table, Tag, when } from "../ui";
import { ProjectKnowledge } from "./Knowledge";
import { LatestRuns, RunTable } from "./Runs";

type Draft = Pick<Project, "name" | "description" | "client_label">;

function ProjectForm({ initial, submit, onSave }: { initial: Draft; submit: string; onSave: (d: Draft) => Promise<void> }) {
  const [draft, setDraft] = useState(initial);
  const { busy, error, run } = useAction();
  const set = (key: keyof Draft) => (e: { target: { value: string } }) => setDraft({ ...draft, [key]: e.target.value });
  const save = (e: FormEvent) => {
    e.preventDefault();
    run(() => onSave(draft), submit === "Create project" ? `Project “${draft.name.trim()}” created` : undefined);
  };
  return (
    <form onSubmit={save} className="form">
      <div className="fields">
        <Field label="Name">
          <input required maxLength={80} value={draft.name} onChange={set("name")} />
        </Field>
        <Field label="Client (optional)">
          <input maxLength={80} value={draft.client_label} onChange={set("client_label")} />
        </Field>
      </div>
      <Field label="Description (optional)">
        <textarea maxLength={600} rows={3} value={draft.description} onChange={set("description")} />
      </Field>
      <ErrorNote message={error} />
      <Busy className="button primary" busy={busy} disabled={!draft.name.trim()}>
        {submit}
      </Busy>
    </form>
  );
}

export function Projects() {
  const { canWrite } = useSession();
  const [archived, setArchived] = useState(false);
  const projects = useApi<Project[]>(`/api/projects?include_archived=${archived}`);
  return (
    <Page
      title="Projects"
      intro="Group test runs by client work."
      actions={
        canWrite && (
          <Link className="button primary" to="/projects/new">
            Create project
          </Link>
        )
      }
    >
      {projects.data && (
        <div className="stats">
          <Stat label="Projects shown" value={projects.data.length} />
          <Stat label="Runs across them" value={projects.data.reduce((n, p) => n + p.run_count, 0)} />
          <Stat label="Most recent run" value={when(Math.max(0, ...projects.data.map((p) => p.last_run_at ?? 0)))} />
        </div>
      )}
      <Card
        title="Your projects"
        aside={
          <label className="check">
            <input type="checkbox" role="switch" checked={archived} onChange={(e) => setArchived(e.target.checked)} /> Show archived
          </label>
        }
      >
        <Load from={projects}>
          {(rows) =>
            rows.length === 0 ? (
              <Empty title="No projects yet">
                Name one to start collecting its runs, notes and known issues.
                {canWrite && (
                  <>
                    {" "}
                    <Link to="/projects/new">Create a project</Link>
                  </>
                )}
              </Empty>
            ) : (
              <Table label="Projects" head={["Project", "Client", "Runs", "Last run", <span key="a" className="visually-hidden">Actions</span>]}>
                {rows.map((p) => (
                  <tr key={p.id}>
                    <td>
                      <Link to={`/projects/${p.id}`}>{p.name}</Link> {p.archived && <Tag>archived</Tag>}
                    </td>
                    <td>{p.client_label || "-"}</td>
                    <td className="num">{p.run_count}</td>
                    <td className="muted">{when(p.last_run_at)}</td>
                    <td className="actions">
                      <ActionMenu
                        label={`Actions for ${p.name}`}
                        items={[
                          { label: "Open project", to: `/projects/${p.id}` },
                          ...(canWrite && !p.archived ? [{ label: "Start test run", to: `/runs/new?project=${p.id}` }] : []),
                          { label: "Analytics", to: `/analytics?project_id=${p.id}` },
                          { label: "Dashboard for this project", to: `/?project=${p.id}` },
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

export function NewProject() {
  const { canWrite } = useSession();
  const navigate = useNavigate();
  return (
    <Page title="Create project" back={{ to: "/projects", label: "Projects" }} intro="A project groups the runs, notes and known issues for one client or product.">
      {canWrite ? (
        <Card title="Project details">
          <ProjectForm
            initial={{ name: "", description: "", client_label: "" }}
            submit="Create project"
            onSave={async (d) => navigate(`/projects/${(await post<Project>("/api/projects", d)).id}`)}
          />
        </Card>
      ) : (
        <Empty title="Read-only access">Viewers cannot create projects. Ask a workspace owner for the member role.</Empty>
      )}
    </Page>
  );
}

export function ProjectDetail() {
  const { projectId } = useParams();
  const project = useApi<Project>(`/api/projects/${projectId}`, undefined, true);
  const runs = useApi<RunListItem[]>(`/api/runs?project_id=${projectId}`, (r) => !!r?.some((x) => isActive(x.status)));
  const { busy, error, run } = useAction();
  const [saved, setSaved] = useState(false);

  return (
    <Page
      title={project.data?.name ?? "Project"}
      back={{ to: "/projects", label: "Projects" }}
      intro={project.data?.client_label}
      actions={
        project.data && (
          <>
            <Link className="button" to={`/analytics?project_id=${projectId}`}>
              Analytics
            </Link>
            <Link className="button" to={`/?project=${projectId}`}>
              Dashboard
            </Link>
            {!project.data.archived && (
              <Link className="button primary" to={`/runs/new?project=${projectId}`}>
                Start test run
              </Link>
            )}
          </>
        )
      }
    >
      <Load from={project}>
        {(p) => (
          <>
            {p.archived && <p className="note warn">This project is archived. Its history stays readable; new runs are disabled.</p>}
            <div className="stats">
              <Stat label="Runs" value={p.run_count} />
              <Stat label="Last run" value={when(p.last_run_at)} />
              <Stat label="Created" value={when(p.created_at)} />
            </div>
            <h2 className="section">Tester knowledge</h2>
            <ProjectKnowledge projectId={p.id} />
            <Card title="Run history">
              <Load from={runs}>
                {(rows) => (rows.length === 0 ? <Empty title="No runs in this project yet">Start a test run to see its results here.</Empty> : <RunTable runs={rows} />)}
              </Load>
            </Card>
            <div className="stack">
              <Card title="Details">
                <ProjectForm
                  key={p.updated_at}
                  initial={p}
                  submit="Save changes"
                  onSave={async (d) => {
                    await patch(`/api/projects/${p.id}`, {
                      name: d.name,
                      description: d.description,
                      client_label: d.client_label,
                    });
                    setSaved(true);
                    project.reload();
                  }}
                />
                {saved && (
                  <p className="note ok" role="status">
                    Saved.
                  </p>
                )}
              </Card>
              <Notifications key={`n${p.updated_at}`} project={p} onSaved={() => project.reload()} />
              <Card title={p.archived ? "Restore" : "Archive"}>
                <p>
                  {p.archived
                    ? "Return this project to the active list."
                    : "Hide this project from active lists. No runs or reports are deleted."}
                </p>
                <ErrorNote message={error} />
                <Busy
                  busy={busy}
                  onClick={() =>
                    run(async () => {
                      await patch(`/api/projects/${p.id}`, { archived: !p.archived });
                      project.reload();
                    }, p.archived ? "Project restored" : "Project archived")
                  }
                >
                  {p.archived ? "Restore project" : "Archive project"}
                </Busy>
              </Card>
            </div>
          </>
        )}
      </Load>
    </Page>
  );
}
