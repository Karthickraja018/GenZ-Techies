import { useState } from "react";
import { Link, useNavigate } from "react-router";
import { post } from "../api";
import { JourneyWizard, StepList } from "../components/JourneyWizard";
import { useAction, useApi, useRunModels } from "../hooks";
import type { Application, JourneyDef, Preflight, Status, Twin } from "../types";
import { Badge, Busy, Card, ErrorNote, Field, Load, Page, Tag } from "../ui";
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

const hostName = (url: string) => {
  try {
    return new URL(url).hostname.replace(/^www\./, "");
  } catch {
    return "My website";
  }
};

/** First run for someone new: a website, a task in plain words, a few testers, start. */
export default function QuickStart() {
  const status = useApi<Status>("/api/status");
  const twins = useApi<Twin[]>("/api/twins?status=active");
  const journeys = useApi<JourneyDef[]>("/api/journeys");
  const { llm, lanes, ready } = useRunModels();
  const navigate = useNavigate();

  const [step, setStep] = useState<Step>("site");
  const [kind, setKind] = useState<"own" | "demo">("own");
  const [url, setUrl] = useState("");
  const [app, setApp] = useState<Application>();
  const [reach, setReach] = useState<Preflight>();
  const [journey, setJourney] = useState<JourneyDef>();
  const [chosen, setChosen] = useState<string[]>();
  const [added, setAdded] = useState<string[]>([]);
  const siteAction = useAction();
  const testerAction = useAction();
  const runAction = useAction();

  const demo = kind === "demo";
  const testers = twins.data ?? [];
  // preset ids differ per workspace: match the defaults by their ending
  const selected = chosen ?? testers.filter((t) => DEFAULT_TESTERS.some((d) => t.id === d || t.id.endsWith(`_${d}`))).map((t) => t.id);
  const toggle = (id: string) => setChosen(selected.includes(id) ? selected.filter((x) => x !== id) : [...selected, id]);

  const useSite = () =>
    siteAction.run(async () => {
      if (demo) {
        setApp(undefined);
        setJourney(undefined);
        setStep("task");
        return;
      }
      const address = url.trim().replace(/\/+$/, "");
      const created =
        app && app.environments[0]?.base_url === address
          ? app
          : await post<Application>("/api/applications", {
              name: hostName(address),
              description: "Added with Quick start",
              environments: [{ name: "Default", base_url: address }],
            });
      setApp(created);
      const check = await post<Preflight>(`/api/applications/${created.id}/environments/${created.environments[0].id}/check`);
      setReach(check);
      if (!check.ok) throw new Error(`We could not open ${address}: ${check.reason ?? "no answer"}. Check the address and try again.`);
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
      const body = demo
        ? { journey: journey!.id, version: "v1", twins: selected, use_history: true }
        : { journey: journey!.id, version: "1.0", application_id: app!.id, environment_id: app!.environments[0].id, twins: selected, use_history: true };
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
            <fieldset className="segmented">
              <legend>Website</legend>
              <label className="check pick">
                <input type="radio" name="site" checked={!demo} onChange={() => setKind("own")} />
                My own website
              </label>
              <label className="check pick">
                <input type="radio" name="site" checked={demo} onChange={() => setKind("demo")} />
                Try the built-in demo shop
              </label>
            </fieldset>
            {!demo && (
              <Field label="Website address" hint="A test or staging address is best: testers really click and type. Example: https://staging.example.com">
                <input type="url" required placeholder="https://" maxLength={500} value={url} onChange={(e) => setUrl(e.target.value)} />
              </Field>
            )}
            {demo && <p className="muted small">The demo shop has planted usability problems, so you can see what a report looks like.</p>}
            {reach && !reach.ok && <Badge value="failed" label="not reachable" />}
            <ErrorNote message={siteAction.error} />
            <div className="row">
              <Busy className="button primary" type="button" busy={siteAction.busy} disabled={!demo && !/^https?:\/\/\S+\.\S+/.test(url.trim())} onClick={useSite}>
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
          <JourneyWizard
            apps={[app]}
            initialApp={app.id}
            lockApp
            onSaved={(j) => {
              setJourney(j);
              setStep("testers");
            }}
          />
          <button type="button" className="button" onClick={() => setStep("site")}>
            Change website
          </button>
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
                <dd>{demo ? "Built-in demo shop (v1)" : app?.environments[0].base_url}</dd>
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
