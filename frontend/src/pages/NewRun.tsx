import { useState, type FormEvent } from "react";
import { Link, useNavigate, useSearchParams } from "react-router";
import { post } from "../api";
import { useAction, useApi } from "../hooks";
import type { Application, JourneyDef, LlmSetup, Persona, Preflight, Project, Status, Twin } from "../types";
import { Badge, Busy, Card, ErrorNote, Field, Load, Page, Tag } from "../ui";

export default function NewRun() {
  const [params] = useSearchParams();
  const status = useApi<Status>("/api/status");
  const llm = useApi<LlmSetup>("/api/llm"); // includes the keys saved in this workspace
  const journeys = useApi<JourneyDef[]>("/api/journeys");
  const apps = useApi<Application[]>("/api/applications");
  const personas = useApi<Persona[]>("/api/personas");
  const twins = useApi<Twin[]>("/api/twins?status=active");
  const projects = useApi<Project[]>("/api/projects");
  const navigate = useNavigate();
  const { busy, error, run } = useAction();
  const check = useAction();

  const [project, setProject] = useState(params.get("project") ?? "");
  const [target, setTarget] = useState(params.get("application") ?? "demo-shop");
  const [environment, setEnvironment] = useState("");
  const [chosenJourney, setJourney] = useState("");
  const [version, setVersion] = useState("v1");
  const [appVersion, setAppVersion] = useState("");
  const [kind, setKind] = useState<"twins" | "personas">("twins");
  const [selected, setSelected] = useState<string[]>(["first_time", "low_vision", "impatient"]);
  const [useHistory, setUseHistory] = useState(true);
  const [preflight, setPreflight] = useState<Preflight>();

  const app = apps.data?.find((a) => a.id === target);
  const env = app?.environments.find((e) => e.id === environment) ?? app?.environments[0];
  const forTarget = (journeys.data ?? []).filter((j) => j.application_id === target);
  const journey = forTarget.find((j) => j.id === chosenJourney) ?? forTarget.find((j) => j.id === "buy") ?? forTarget[0];
  // the ready models for choosing steps, in the order tried: the primary screenshot provider's first
  const order = llm.data?.routes.image[llm.data.routing.image ?? "default"] ?? [];
  const lanes = order.flatMap((lane) => llm.data!.models.filter((m) => m.lane === lane && m.ready && m.roles.includes("decide")));
  const llmReady = lanes.length > 0 && !!llm.data?.models.some((m) => m.ready && m.roles.includes("analyse"));
  const options =
    kind === "twins"
      ? (twins.data ?? []).map((t) => ({ id: t.id, name: t.profile.name, note: `${t.profile.goals.primary} (version ${t.current_version})`, steps: t.profile.limits.max_steps }))
      : (personas.data ?? []).map((p) => ({ id: p.id, name: p.name, note: p.goal_style, steps: 30 }));
  // preset ids differ per workspace: match the default choices by their ending
  const chosen = options.filter((o) => selected.some((s) => o.id === s || o.id.endsWith(`_${s}`))).map((o) => o.id);
  const toggle = (id: string) => setSelected(chosen.includes(id) ? chosen.filter((x) => x !== id) : [...chosen, id]);

  // upper bound: every participant uses its whole step budget (one LLM decision per step)
  const decisions = options.filter((o) => chosen.includes(o.id)).reduce((n, o) => n + Math.min(o.steps, journey?.max_steps ?? 60), 0);
  // a step in a real browser plus the model's reply takes seconds, however high the provider's limit is
  const rpm = llmReady ? Math.min(12, Math.max(1, lanes[0].rpm)) : 10;

  const submit = (e: FormEvent) => {
    e.preventDefault();
    run(async () => {
      const external = target !== "demo-shop";
      const body = {
        journey: journey?.id,
        version: external ? appVersion : version,
        project_id: project || null,
        ...(external ? { application_id: target, environment_id: env?.id } : {}),
        ...(kind === "twins" ? { twins: chosen, use_history: useHistory } : { personas: chosen }),
      };
      const created = await post<{ run_id: string }>("/api/runs", body);
      navigate(`/runs/${created.run_id}`);
    }, "Run queued. This page follows its progress.");
  };

  return (
    <Page title="New test run" intro="Choose what to test and who tests it. Runs execute one at a time on the server.">
      <Load from={status}>
        {(s) => (
          <>
            {!s.worker_enabled && <p className="note warn">The server's worker is off, so a queued run waits for another worker to claim it.</p>}
            <form onSubmit={submit} className="split">
              <div className="stack">
                <Card title="What to test">
                  <div className="form">
                    <Field label="Project (optional)" hint="Project runs receive the project's tester notes and known issues before they start.">
                      <select value={project} onChange={(e) => setProject(e.target.value)}>
                        <option value="">No project</option>
                        {projects.data?.map((p) => (
                          <option key={p.id} value={p.id}>
                            {p.name}
                          </option>
                        ))}
                      </select>
                    </Field>
                    <Field label="Application">
                      <select
                        value={target}
                        onChange={(e) => {
                          setTarget(e.target.value);
                          setJourney("");
                          setEnvironment("");
                          setPreflight(undefined);
                        }}
                      >
                        <option value="demo-shop">Built-in demo shop</option>
                        {apps.data?.map((a) => (
                          <option key={a.id} value={a.id}>
                            {a.name}
                          </option>
                        ))}
                      </select>
                    </Field>
                    {app ? (
                      <>
                        <Field label="Environment" hint={env?.base_url}>
                          <select value={env?.id} onChange={(e) => (setEnvironment(e.target.value), setPreflight(undefined))}>
                            {app.environments.map((x) => (
                              <option key={x.id} value={x.id}>
                                {x.name}
                              </option>
                            ))}
                          </select>
                        </Field>
                        <Field label="Application version or build" hint="Recorded with the run and used to compare versions.">
                          <input required pattern="[A-Za-z0-9._\-]{1,40}" value={appVersion} onChange={(e) => setAppVersion(e.target.value)} />
                        </Field>
                      </>
                    ) : (
                      <Field label="Demo shop version" hint="v1 has planted problems; v2 is the corrected version.">
                        <select value={version} onChange={(e) => setVersion(e.target.value)}>
                          {s.shop_versions.map((v) => (
                            <option key={v} value={v}>
                              {v}
                            </option>
                          ))}
                        </select>
                      </Field>
                    )}
                    <Field label="Journey" hint={journey?.goal}>
                      <select value={journey?.id ?? ""} onChange={(e) => setJourney(e.target.value)}>
                        {forTarget.length === 0 && <option value="">No active journey for this application</option>}
                        {forTarget.map((j) => (
                          <option key={j.id} value={j.id}>
                            {j.name}
                            {j.source === "custom" ? ` (version ${j.version})` : ""}
                          </option>
                        ))}
                      </select>
                    </Field>
                    {app && forTarget.length === 0 && (
                      <p>
                        <Link to={`/journeys/new?application=${app.id}`}>Create a journey for {app.name}</Link>
                      </p>
                    )}
                    {app && env && journey && (
                      <div className="row">
                        <Busy
                          type="button"
                          busy={check.busy}
                          onClick={() => check.run(async () => setPreflight(await post<Preflight>(`/api/applications/${app.id}/environments/${env.id}/check?path=${encodeURIComponent(journey.start_path)}`)))}
                        >
                          Check the start page
                        </Busy>
                        {preflight && (
                          <span role="status">
                            <Badge value={preflight.ok ? "done" : "failed"} label={preflight.ok ? `reachable (${preflight.ms} ms)` : "not reachable"} /> {preflight.reason}
                          </span>
                        )}
                      </div>
                    )}
                    <ErrorNote message={check.error} />
                    <ErrorNote message={llm.error} />
                  </div>
                </Card>

                <Card title="Who tests it" aside={<Link to="/twins">Manage twins</Link>}>
                  <div className="form">
                    <fieldset className="picks">
                      <legend>Participant type</legend>
                      <label className="check pick">
                        <input type="radio" name="kind" checked={kind === "twins"} onChange={() => setKind("twins")} />
                        Digital twins (versioned, history is recorded)
                      </label>
                      <label className="check pick">
                        <input type="radio" name="kind" checked={kind === "personas"} onChange={() => setKind("personas")} />
                        Preset personas (no history)
                      </label>
                    </fieldset>
                    <fieldset>
                      <legend>Participants ({chosen.length} selected, 8 at most)</legend>
                      <ErrorNote message={kind === "twins" ? twins.error : personas.error} />
                      <div className="picks">
                      {options.map((o) => (
                        <label className="check pick" key={o.id}>
                          <input type="checkbox" checked={chosen.includes(o.id)} onChange={() => toggle(o.id)} />
                          <span>
                            <strong>{o.name}</strong> <Tag>{o.id}</Tag>
                            <span className="muted small block">{o.note}</span>
                          </span>
                        </label>
                      ))}
                      </div>
                    </fieldset>
                    {chosen.length < 3 && <p className="note warn">The demo requirement is at least 3 participants.</p>}
                    {kind === "twins" && (
                      <label className="check">
                        <input type="checkbox" role="switch" checked={useHistory} onChange={(e) => setUseHistory(e.target.checked)} />
                        Give twins their accepted history (turn off for a baseline run)
                      </label>
                    )}
                  </div>
                </Card>
              </div>
              <div>
                <Card title="Run summary" className="sticky">
                  <dl className="facts">
                    <dt>Target</dt>
                    <dd>{app ? `${app.name}, ${env?.name ?? ""}` : "Demo shop"}</dd>
                    <dt>Build</dt>
                    <dd>{(app ? appVersion : version) || "not set"}</dd>
                    <dt>Task</dt>
                    <dd>{journey?.name ?? "none chosen"}</dd>
                    <dt>Testers</dt>
                    <dd>{options.filter((o) => chosen.includes(o.id)).map((o) => o.name).join(", ") || "none chosen"}</dd>
                    <dt>Decisions</dt>
                    <dd>up to {decisions}</dd>
                    <dt>Time</dt>
                    <dd>up to {Math.ceil(decisions / rpm)} min, usually less</dd>
                    <dt>Token limit</dt>
                    <dd>{s.token_budget.toLocaleString()}</dd>
                  </dl>
                  {llm.data && !llmReady && (
                    <p className="note warn">
                      An AI model chooses each action and writes the findings, and no API key is set.{" "}
                      <Link to="/ai-providers">Add an API key</Link> to start a run.
                    </p>
                  )}
                  {llmReady && (
                    <p className="muted small">
                      <code translate="no">{lanes[0].model}</code> chooses each action and writes the findings
                      {lanes.length > 1 && `, with ${lanes.length - 1} ${lanes.length === 2 ? "model" : "models"} standing by`}.{" "}
                      <Link to="/ai-providers">Change the order</Link>. Near the token limit the run stops sending screenshots, then
                      stops the participants and keeps the rest for the findings.
                    </p>
                  )}
                  <ErrorNote message={error} />
                  <Busy className="button primary wide" busy={busy} disabled={!llmReady || !journey || chosen.length < 1 || chosen.length > 8} aria-describedby="run-hint">
                    Start run
                  </Busy>
                  <span id="run-hint" className="muted small" aria-live="polite">
                    {busy
                      ? "Checking the target and queueing the run…"
                      : llm.data && !llmReady
                        ? "Add an API key to start."
                        : !journey
                          ? "Choose a journey to start."
                          : chosen.length < 1
                            ? "Choose at least 1 participant."
                            : chosen.length > 8
                              ? "Choose 8 participants or fewer."
                              : `${chosen.length} participants on ${journey.name}.`}
                  </span>
                </Card>
              </div>
            </form>
          </>
        )}
      </Load>
    </Page>
  );
}
