import { useState } from "react";
import { Link, useNavigate } from "react-router";
import { post } from "../api";
import { JourneyWizard, StepList } from "../components/JourneyWizard";
import { useAction, useApi, useRunModels } from "../hooks";
import type { Application, JourneyDef, Project, QuickTarget, Status, Twin } from "../types";
import { Busy, Card, ErrorNote, Field, Load, Page, Tag } from "../ui";
import { TemplateGallery } from "./TwinForm";

type Step = "site" | "task" | "testers" | "run";
const STEPS: { id: Step; label: string }[] = [
  { id: "site", label: "Your website" },
  { id: "task", label: "The task" },
  { id: "testers", label: "The testers" },
  { id: "run", label: "Start" },
];
const DEFAULT_TESTERS = ["first_time", "low_vision", "impatient"];
const MAX_TESTERS = 8;

const NEW = "new";
const DEMO = "demo";

/** One entry per website: a record whose addresses another one already has is left out (the server picks the same way). */
const onePerSite = (apps: Application[]) => {
  const kept: Application[] = [];
  [...apps]
    .sort((a, b) => b.environments.length - a.environments.length || a.created_at - b.created_at)
    .forEach((app) => {
      const covered = kept.some((k) => app.environments.every((e) => k.environments.some((x) => x.site === e.site)));
      if (!covered) kept.push(app);
    });
  return kept.sort((a, b) => a.name.localeCompare(b.name));
};

/** First run for someone new: a website, a task in plain words, a few testers, start. */
export default function QuickStart() {
  const status = useApi<Status>("/api/status");
  const twins = useApi<Twin[]>("/api/twins?status=active");
  const journeys = useApi<JourneyDef[]>("/api/journeys");
  const apps = useApi<Application[]>("/api/applications");
  const projects = useApi<Project[]>("/api/projects");
  const { llm, lanes, ready } = useRunModels();
  const navigate = useNavigate();

  const [step, setStep] = useState<Step>("site");
  const [site, setSite] = useState(NEW); // NEW, DEMO or an application id
  const [envChoice, setEnvChoice] = useState("");
  const [url, setUrl] = useState("");
  const [projectChoice, setProject] = useState<string>(); // undefined until chosen: follows the application
  const [projectName, setProjectName] = useState("");
  const [target, setTarget] = useState<QuickTarget>();
  const [writing, setWriting] = useState(false);
  const [journey, setJourney] = useState<JourneyDef>();
  const [chosen, setChosen] = useState<string[]>();
  const [added, setAdded] = useState<string[]>([]);
  const siteAction = useAction();
  const testerAction = useAction();
  const runAction = useAction();

  const demo = site === DEMO;
  const choices = onePerSite(apps.data ?? []);
  const picked = choices.find((a) => a.id === site);
  const pickedEnv = picked?.environments.find((e) => e.id === envChoice) ?? picked?.environments[0];
  const project = projectChoice ?? (projects.data?.some((p) => p.id === picked?.project_id) ? picked!.project_id! : "");
  const app = target?.application ?? undefined;
  const env = app?.environments.find((e) => e.id === target?.environment_id);

  // tasks saved for this website, including any saved on a second record of it
  const sameSite = app
    ? [app, ...(apps.data ?? []).filter((a) => a.id !== app.id && a.environments.some((e) => e.site === env?.site))]
    : [];
  const saved = (journeys.data ?? []).filter((j) => sameSite.some((a) => a.id === j.application_id));
  // a run must name the application its journey belongs to
  const runApp = sameSite.find((a) => a.id === journey?.application_id) ?? app;
  const runEnv = runApp?.id === app?.id ? env : runApp?.environments.find((e) => e.site === env?.site);

  const ready1 =
    (site !== NEW || /^https?:\/\/\S+\.\S+/.test(url.trim())) && (project !== NEW || !!projectName.trim()) && (demo || site === NEW || !!picked);
  const testers = twins.data ?? [];
  // preset ids differ per workspace: match the defaults by their ending
  const selected = chosen ?? testers.filter((t) => DEFAULT_TESTERS.some((d) => t.id === d || t.id.endsWith(`_${d}`))).map((t) => t.id);
  const toggle = (id: string) => setChosen(selected.includes(id) ? selected.filter((x) => x !== id) : [...selected, id]);

  const useSite = () =>
    siteAction.run(async () => {
      const found = await post<QuickTarget>("/api/quick-start/target", {
        ...(demo ? {} : site === NEW ? { url: url.trim() } : { application_id: site, environment_id: pickedEnv?.id }),
        ...(project === NEW ? { project_name: projectName.trim() } : project ? { project_id: project } : {}),
      });
      // keep the journey only while the website stays the same
      if (found.application?.id !== target?.application?.id || found.environment_id !== target?.environment_id) {
        setJourney(undefined);
        setWriting(false);
      }
      setTarget(found);
      // from here on, what was just added is an existing choice
      setProject(found.project?.id ?? "");
      if (found.application) {
        setSite(found.application.id);
        setEnvChoice(found.environment_id!);
      }
      if (found.created.project) projects.reload();
      if (found.created.application) apps.reload();
      setStep("task");
    });

  const addTemplate = (profile: Twin["profile"]) =>
    testerAction.run(async () => {
      const twin = await post<Twin>("/api/twins", { profile });
      setAdded((a) => [...a, twin.id]);
      setChosen([...selected, twin.id]);
      twins.reload();
    }, "Tester added.");

  const start = () =>
    runAction.run(async () => {
      const common = { journey: journey!.id, twins: selected, use_history: true, project_id: target?.project?.id ?? null };
      const body = demo
        ? { ...common, version: "v1" }
        : { ...common, version: "1.0", application_id: runApp!.id, environment_id: runEnv!.id };
      const created = await post<{ run_id: string }>("/api/runs", body);
      navigate(`/runs/${created.run_id}`);
    }, "Run queued. This page follows its progress.");

  const demoJourneys = (journeys.data ?? []).filter((j) => j.application_id === "demo-shop");
  const names = testers.filter((t) => selected.includes(t.id)).map((t) => t.profile.name);

  return (
    <Page title="Quick start" intro="Test your website with simulated people in four steps. Everything you create here can be changed later.">
      <StepList steps={STEPS} current={step} />
      {llm.data && !ready && (
        <p className="note warn">
          An AI model plays each tester, and no API key is set yet. <Link to="/ai-providers">Add an API key</Link> first; it takes a minute.
        </p>
      )}

      {step === "site" && (
        <Card title="Which website should be tested?">
          <div className="form">
            <Field label="Application" hint={pickedEnv?.base_url}>
              <select
                value={site}
                onChange={(e) => {
                  setSite(e.target.value);
                  setEnvChoice("");
                  setProject(undefined);
                  siteAction.setError(undefined);
                }}
              >
                <option value={NEW}>Add a new website…</option>
                {choices.length > 0 && (
                  <optgroup label="Your applications">
                    {choices.map((a) => (
                      <option key={a.id} value={a.id}>
                        {a.name}
                      </option>
                    ))}
                  </optgroup>
                )}
                <option value={DEMO}>Try the built-in demo shop</option>
              </select>
            </Field>
            <ErrorNote message={apps.error} />
            {site === NEW && (
              <Field label="Website address" hint="A test or staging address is best: testers really click and type. An address you tested before is not added twice. Example: https://staging.example.com">
                <input type="url" required placeholder="https://" maxLength={500} value={url} onChange={(e) => setUrl(e.target.value)} />
              </Field>
            )}
            {picked && picked.environments.length > 1 && (
              <Field label="Environment">
                <select value={pickedEnv?.id} onChange={(e) => setEnvChoice(e.target.value)}>
                  {picked.environments.map((x) => (
                    <option key={x.id} value={x.id}>
                      {x.name}
                    </option>
                  ))}
                </select>
              </Field>
            )}
            {demo && <p className="muted small">The demo shop has planted usability problems, so you can see what a report looks like.</p>}
            <Field label="Project (optional)" hint="Groups the runs, notes and known issues for one client or product.">
              <select value={project} onChange={(e) => setProject(e.target.value)}>
                <option value="">No project</option>
                <option value={NEW}>Add a new project…</option>
                {!!projects.data?.length && (
                  <optgroup label="Your projects">
                    {projects.data.map((p) => (
                      <option key={p.id} value={p.id}>
                        {p.name}
                      </option>
                    ))}
                  </optgroup>
                )}
              </select>
            </Field>
            <ErrorNote message={projects.error} />
            {project === NEW && (
              <Field label="New project name" hint="If a project already has this name, it is used.">
                <input required maxLength={80} value={projectName} onChange={(e) => setProjectName(e.target.value)} />
              </Field>
            )}
            <ErrorNote message={siteAction.error} />
            <div className="row">
              <Busy className="button primary" type="button" busy={siteAction.busy} disabled={!ready1} onClick={useSite}>
                Continue
              </Busy>
            </div>
          </div>
        </Card>
      )}

      {step === "task" && demo && (
        <Card title="What should the testers try to do?">
          <Load from={journeys}>
            {() => (
              <div className="form">
                <fieldset className="picks">
                  <legend>Task</legend>
                  {demoJourneys.map((j) => (
                    <label key={j.id} className="check pick">
                      <input type="radio" name="journey" checked={journey?.id === j.id} onChange={() => setJourney(j)} />
                      <span>
                        <strong>{j.name}</strong>
                        <span className="muted small block">{j.goal}</span>
                      </span>
                    </label>
                  ))}
                </fieldset>
                <div className="row">
                  <button type="button" className="button" onClick={() => setStep("site")}>
                    Back
                  </button>
                  <button type="button" className="button primary" disabled={!journey} onClick={() => setStep("testers")}>
                    Continue
                  </button>
                </div>
              </div>
            )}
          </Load>
        </Card>
      )}

      {step === "task" && !demo && app && (
        <>
          <p className="note ok" role="status">
            {target!.created.application ? `Added ${app.name} to your applications.` : `Using your application ${app.name}; nothing new was added.`}
          </p>
          <Load from={journeys}>
            {() =>
              saved.length > 0 && !writing ? (
                <Card title="What should the testers try to do?">
                  <div className="form">
                    <fieldset className="picks">
                      <legend>Saved tasks for this website</legend>
                      {saved.map((j) => (
                        <label key={j.id} className="check pick">
                          <input type="radio" name="journey" checked={journey?.id === j.id} onChange={() => setJourney(j)} />
                          <span>
                            <strong>{j.name}</strong>
                            <span className="muted small block">{j.goal}</span>
                          </span>
                        </label>
                      ))}
                    </fieldset>
                    <div className="row">
                      <button type="button" className="button primary" disabled={!journey} onClick={() => setStep("testers")}>
                        Continue
                      </button>
                      <button type="button" className="button" onClick={() => setWriting(true)}>
                        Describe a new task
                      </button>
                    </div>
                  </div>
                </Card>
              ) : (
                <JourneyWizard
                  apps={[app]}
                  initialApp={app.id}
                  initialEnv={env?.id}
                  lockApp
                  onSaved={(j) => {
                    setJourney(j);
                    setWriting(false);
                    journeys.reload();
                    setStep("testers");
                  }}
                />
              )
            }
          </Load>
          <div className="row">
            <button type="button" className="button" onClick={() => setStep("site")}>
              Change website
            </button>
          </div>
        </>
      )}

      {step === "testers" && (
        <>
          <Card title="Who should test it?" aside={<span className="muted small">{selected.length} chosen, {MAX_TESTERS} at most</span>}>
            <Load from={twins}>
              {(rows) => (
                <div className="picks">
                  {rows.map((t) => (
                    <label className="check pick" key={t.id}>
                      <input type="checkbox" checked={selected.includes(t.id)} onChange={() => toggle(t.id)} />
                      <span>
                        <strong>{t.profile.name}</strong> {added.includes(t.id) && <Tag>new</Tag>}
                        <span className="muted small block">{t.profile.description}</span>
                      </span>
                    </label>
                  ))}
                </div>
              )}
            </Load>
          </Card>
          <Card title="Add another kind of person (optional)">
            <p className="muted small">Each click adds a tester to your workspace and selects it. You can fine-tune them later under Digital twins.</p>
            <ErrorNote message={testerAction.error} />
            <TemplateGallery onPick={(_, profile) => !testerAction.busy && addTemplate(profile)} />
          </Card>
          <div className="row">
            <button type="button" className="button" onClick={() => setStep("task")}>
              Back
            </button>
            <button type="button" className="button primary" disabled={selected.length < 1 || selected.length > MAX_TESTERS} onClick={() => setStep("run")}>
              Continue
            </button>
          </div>
        </>
      )}

      {step === "run" && journey && (
        <Load from={status}>
          {(s) => (
            <Card title="Ready to start">
              <dl className="facts">
                <dt>Website</dt>
                <dd>{demo ? "Built-in demo shop (v1)" : runEnv?.base_url}</dd>
                <dt>Project</dt>
                <dd>{target?.project?.name ?? "none"}</dd>
                <dt>Task</dt>
                <dd>{journey.goal}</dd>
                <dt>Testers</dt>
                <dd>{names.join(", ")}</dd>
                <dt>Time</dt>
                <dd>usually a few minutes; each tester takes up to {journey.max_steps} steps</dd>
                <dt>Token limit</dt>
                <dd>{s.token_budget.toLocaleString()}</dd>
              </dl>
              {ready && (
                <p className="muted small">
                  <code translate="no">{lanes[0].model}</code> plays the testers and writes the findings.
                </p>
              )}
              <ErrorNote message={runAction.error} />
              <div className="row">
                <button type="button" className="button" onClick={() => setStep("testers")}>
                  Back
                </button>
                <Busy className="button primary" type="button" busy={runAction.busy} disabled={!ready || selected.length < 1} onClick={start}>
                  Start run
                </Busy>
              </div>
            </Card>
          )}
        </Load>
      )}
    </Page>
  );
}
