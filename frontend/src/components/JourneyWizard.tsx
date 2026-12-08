import { useState } from "react";
import { Link } from "react-router";
import { post } from "../api";
import { useAction } from "../hooks";
import type { Application, JourneyDef, JourneyDraft, SiteScan, SuccessCheck } from "../types";
import { Badge, Busy, Card, ErrorNote, Field } from "../ui";

const EXAMPLES = ["Sign up for an account", "Buy any product and complete checkout", "Find the contact details", "Book an appointment", "Search for a product and open it"];

type Step = "where" | "what" | "review";
const STEPS: { id: Step; label: string }[] = [
  { id: "where", label: "Look at the site" },
  { id: "what", label: "Describe the task" },
  { id: "review", label: "Check and save" },
];

const manualDraft = (scan: SiteScan, description: string): JourneyDraft => ({
  name: description.slice(0, 80) || "New journey",
  goal: description,
  start_path: scan.pages[0]?.path ?? "",
  finish_path: "",
  success: { url_contains: "", text_contains: "", selector: "" },
  test_data: {},
  max_steps: 30,
  expected_max_pages: null,
  explanation: "",
});

/** A finish page's address part to look for: the last path segment, without a query. */
const addressPart = (path: string) => path.split("?")[0].split("/").filter(Boolean).pop() ?? path;

export function StepList({ steps, current }: { steps: { id: string; label: string }[]; current: string }) {
  const at = steps.findIndex((s) => s.id === current);
  return (
    <ol className="wizard-steps" aria-label="Steps">
      {steps.map((s, i) => (
        <li key={s.id} aria-current={i === at ? "step" : undefined} className={i < at ? "done" : undefined}>
          {s.label}
        </li>
      ))}
    </ol>
  );
}

/** Create a journey without knowing how the site is built: scan it, describe the task, check the draft, save. */
export function JourneyWizard({ apps, initialApp, initialEnv, lockApp, onSaved }: {
  apps: Application[];
  initialApp?: string;
  initialEnv?: string;
  lockApp?: boolean;
  onSaved: (journey: JourneyDef) => void;
}) {
  const [step, setStep] = useState<Step>("where");
  const [appId, setAppId] = useState(initialApp ?? apps[0]?.id ?? "");
  const app = apps.find((a) => a.id === appId);
  const [envId, setEnvId] = useState(initialEnv ?? app?.environments[0]?.id ?? "");
  const env = app?.environments.find((e) => e.id === envId) ?? app?.environments[0];
  const [startHint, setStartHint] = useState("");
  const [scan, setScan] = useState<SiteScan>();
  const [description, setDescription] = useState("");
  const [draft, setDraft] = useState<JourneyDraft>();
  const [model, setModel] = useState<string>();
  const [check, setCheck] = useState<SuccessCheck>();
  const scanning = useAction();
  const drafting = useAction();
  const checking = useAction();
  const saving = useAction();
  const base = app && env ? `/api/applications/${app.id}/environments/${env.id}` : "";

  const doScan = () =>
    scanning.run(async () => {
      const result = await post<SiteScan>(`${base}/scan`, { start_path: startHint });
      setScan(result);
      if (!result.ok) throw new Error(`The site could not be opened: ${result.reason ?? "unknown reason"}`);
      if (!result.pages.length) throw new Error("No pages could be read on this site. Check the address, or set the journey up in the advanced form.");
      setStep("what");
    });

  const doDraft = () =>
    drafting.run(async () => {
      const result = await post<{ draft: JourneyDraft; model: string }>("/api/journeys/draft", {
        application_id: appId,
        description,
        pages: scan!.pages,
      });
      setDraft(result.draft);
      setModel(result.model);
      setCheck(undefined);
      setStep("review");
    });

  const set = (change: Partial<JourneyDraft>) => {
    setDraft((d) => (d ? { ...d, ...change } : d));
    setCheck(undefined);
  };
  const setSuccess = (change: Partial<JourneyDraft["success"]>) => draft && set({ success: { ...draft.success, ...change } });

  const doCheck = () =>
    checking.run(async () => {
      setCheck(await post<SuccessCheck>(`${base}/check-success`, { path: draft!.finish_path, success: draft!.success }));
    });

  const doSave = () =>
    saving.run(async () => {
      const d = draft!;
      const saved = await post<JourneyDef>("/api/journeys", {
        name: d.name,
        application_id: appId,
        goal: d.goal,
        start_path: d.start_path,
        success: { url_contains: d.success.url_contains, text_contains: d.success.text_contains, selector: "" },
        test_data: d.test_data,
        max_steps: d.max_steps,
        expected_max_pages: d.expected_max_pages,
      });
      onSaved(saved);
    }, "Journey created.");

  const pages = scan?.pages ?? [];
  const onScanned = (path: string) => pages.some((p) => p.path === path);
  const dataRows = Object.entries(draft?.test_data ?? {});

  return (
    <div className="stack">
      <StepList steps={STEPS} current={step} />

      {step === "where" && (
        <Card title="Which site should the testers use?">
          <div className="form">
            {!lockApp && (
              <Field label="Application">
                <select
                  value={appId}
                  onChange={(e) => {
                    setAppId(e.target.value);
                    setEnvId(apps.find((a) => a.id === e.target.value)?.environments[0]?.id ?? "");
                  }}
                >
                  {apps.map((a) => (
                    <option key={a.id} value={a.id}>
                      {a.name}
                    </option>
                  ))}
                </select>
              </Field>
            )}
            {app && app.environments.length > 1 && (
              <Field label="Environment">
                <select value={env?.id} onChange={(e) => setEnvId(e.target.value)}>
                  {app.environments.map((x) => (
                    <option key={x.id} value={x.id}>
                      {x.name}
                    </option>
                  ))}
                </select>
              </Field>
            )}
            {env && (
              <p className="muted small">
                Address: <code>{env.base_url}</code>
              </p>
            )}
            <Field label="Start page (optional)" hint="Leave empty to start at the home page. Example: login or shop/index.html">
              <input maxLength={300} value={startHint} onChange={(e) => setStartHint(e.target.value)} />
            </Field>
            <p className="muted small">
              We open the site in a safe browser and follow its links to list up to 8 pages. Nothing is clicked, typed or submitted. This takes up to half a minute.
            </p>
            <ErrorNote message={scanning.error} />
            <div className="row">
              <Busy className="button primary" type="button" busy={scanning.busy} disabled={!env} onClick={doScan}>
                Look at the site
              </Busy>
              {scanning.busy && (
                <span className="muted small" role="status">
                  Opening the site and following links…
                </span>
              )}
            </div>
          </div>
        </Card>
      )}

      {step === "what" && scan && (
        <div className="split">
          <Card title="What should the tester try to do?">
            <div className="form">
              <Field label="The task, in plain words" hint="Write it as you would tell a friend. The AI turns it into a start page and a way to tell when it is done.">
                <textarea rows={3} minLength={5} maxLength={500} value={description} onChange={(e) => setDescription(e.target.value)} />
              </Field>
              <div className="row" aria-label="Examples">
                <span className="muted small">Examples:</span>
                {EXAMPLES.map((x) => (
                  <button key={x} type="button" className="button sm" onClick={() => setDescription(x)}>
                    {x}
                  </button>
                ))}
              </div>
              <ErrorNote message={drafting.error} />
              <div className="row">
                <button type="button" className="button" onClick={() => setStep("where")}>
                  Back
                </button>
                <Busy className="button primary" type="button" busy={drafting.busy} disabled={description.trim().length < 5} onClick={doDraft}>
                  Draft the journey
                </Busy>
                {drafting.error && (
                  <button
                    type="button"
                    className="button"
                    onClick={() => {
                      setDraft(manualDraft(scan, description.trim()));
                      setModel(undefined);
                      setStep("review");
                    }}
                  >
                    Set it up myself
                  </button>
                )}
              </div>
              {drafting.busy && (
                <p className="muted small" role="status">
                  Drafting… the AI usually answers within 20 seconds.
                </p>
              )}
            </div>
          </Card>
          <Card title={`Pages found (${pages.length})`}>
            <ul className="list scan-pages">
              {pages.map((p) => (
                <li key={p.path}>
                  <strong>{p.title || p.path || "Home page"}</strong>
                  <span className="muted small">/{p.path}</span>
                  {p.forms.length > 0 && <span className="muted small">form: {p.forms.map((f) => f.fields.map((x) => x.name).filter(Boolean).join(", ")).join("; ")}</span>}
                </li>
              ))}
            </ul>
          </Card>
        </div>
      )}

      {step === "review" && draft && (
        <>
          {model && (
            <p className="note warn" role="status">
              Drafted by {model}. Check it before saving: it is a starting point.
            </p>
          )}
          <Card title="In plain words">
            <ol className="flow" aria-label="What a tester does">
              <li>
                <span className="flow-title">Start</span>
                <span>
                  Testers open <code>/{draft.start_path}</code>
                </span>
              </li>
              <li>
                <span className="flow-title">Task</span>
                <span>{draft.goal || "not set"}</span>
              </li>
              <li>
                <span className="flow-title">Done when</span>
                <span>
                  {draft.success.url_contains ? (
                    <>
                      the page address contains <code>{draft.success.url_contains}</code>
                    </>
                  ) : (
                    "not set: choose the finish page below"
                  )}
                  {draft.success.text_contains && <> and the page shows “{draft.success.text_contains}”</>}
                </span>
              </li>
            </ol>
            {draft.explanation && <p className="muted small">{draft.explanation}</p>}
          </Card>
          <div className="grid">
            <Card title="Task">
              <div className="form">
                <Field label="Name">
                  <input required maxLength={80} value={draft.name} onChange={(e) => set({ name: e.target.value })} />
                </Field>
                <Field label="What the tester is told" hint="Given to every tester as their task.">
                  <textarea required minLength={5} maxLength={500} rows={3} value={draft.goal} onChange={(e) => set({ goal: e.target.value })} />
                </Field>
                <Field label="Start page">
                  <select value={draft.start_path} onChange={(e) => set({ start_path: e.target.value })}>
                    {!onScanned(draft.start_path) && <option value={draft.start_path}>/{draft.start_path}</option>}
                    {pages.map((p) => (
                      <option key={p.path} value={p.path}>
                        {p.title ? `${p.title} (/${p.path})` : `/${p.path}`}
                      </option>
                    ))}
                  </select>
                </Field>
              </div>
            </Card>
            <Card title="How we know it worked">
              <div className="form">
                <Field label="Finish page" hint="The page a person sees once the task is done. Pick one, or type its address if the scan could not reach it (e.g. a confirmation page).">
                  <input
                    list="scanned-pages"
                    maxLength={300}
                    value={draft.finish_path}
                    onChange={(e) => {
                      const finish = e.target.value.replace(/^\/+/, "");
                      set({ finish_path: finish, success: { ...draft.success, url_contains: finish ? addressPart(finish) : draft.success.url_contains } });
                    }}
                  />
                </Field>
                <datalist id="scanned-pages">
                  {pages.map((p) => (
                    <option key={p.path} value={p.path}>
                      {p.title}
                    </option>
                  ))}
                </datalist>
                <Field label="The page address contains" hint="Filled in from the finish page. Keep it short and specific to that page.">
                  <input required maxLength={200} value={draft.success.url_contains} onChange={(e) => setSuccess({ url_contains: e.target.value })} />
                </Field>
                <Field label="And the page shows this text (optional)" hint="For example “Thank you for your order”.">
                  <input maxLength={200} value={draft.success.text_contains} onChange={(e) => setSuccess({ text_contains: e.target.value })} />
                </Field>
                <div className="row">
                  <Busy type="button" busy={checking.busy} disabled={!draft.finish_path || !draft.success.url_contains} onClick={doCheck}>
                    Test this check
                  </Busy>
                  {check && (
                    <span role="status">
                      <Badge value={check.matched ? "done" : "failed"} label={check.matched ? "the finish page passes" : "does not pass"} />{" "}
                      {!check.matched &&
                        (check.ok
                          ? `On /${draft.finish_path}: ${check.failed.map((f) => (f === "url_contains" ? "the address does not match" : "the text is not on the page")).join(", ")}. If this page can only be reached by completing the task, that is expected: it is checked during the run.`
                          : `${check.reason ?? ""}. If this page can only be reached by completing the task, it is checked during the run.`)}
                    </span>
                  )}
                </div>
                <ErrorNote message={checking.error} />
              </div>
            </Card>
            <Card title="Details the tester may type">
              <div className="form">
                <p className="note warn">Use test accounts and fake details only. These values are sent to the AI model with every step.</p>
                {dataRows.length === 0 && <p className="muted small">None. Add details if a form on the way needs them.</p>}
                {dataRows.map(([k, v], i) => (
                  <div className="row" key={i}>
                    <input aria-label={`Detail ${i + 1} name`} maxLength={40} value={k} onChange={(e) => set({ test_data: Object.fromEntries(dataRows.map(([kk, vv], j) => (j === i ? [e.target.value, vv] : [kk, vv]))) })} />
                    <input aria-label={`Detail ${i + 1} value`} maxLength={200} value={v} onChange={(e) => set({ test_data: Object.fromEntries(dataRows.map(([kk, vv], j) => (j === i ? [kk, e.target.value] : [kk, vv]))) })} />
                    <button type="button" className="button sm" onClick={() => set({ test_data: Object.fromEntries(dataRows.filter((_, j) => j !== i)) })}>
                      Remove
                    </button>
                  </div>
                ))}
                {dataRows.length < 12 && (
                  <button type="button" className="button sm" onClick={() => set({ test_data: { ...draft.test_data, [`detail_${dataRows.length + 1}`]: "" } })}>
                    Add a detail
                  </button>
                )}
                <Field label="Step limit" hint="A tester who has not finished after this many steps stops.">
                  <input type="number" min={1} max={60} required value={draft.max_steps} onChange={(e) => set({ max_steps: Number(e.target.value) })} />
                </Field>
              </div>
            </Card>
          </div>
          <div className="action-bar">
            <ErrorNote message={saving.error} />
            <button type="button" className="button" onClick={() => setStep("what")}>
              Back
            </button>
            <Busy
              className="button primary"
              type="button"
              busy={saving.busy}
              disabled={!draft.name.trim() || draft.goal.trim().length < 5 || !draft.success.url_contains.trim()}
              onClick={doSave}
            >
              Save journey
            </Busy>
          </div>
        </>
      )}
    </div>
  );
}

export const AdvancedLink = ({ to }: { to: string }) => (
  <p className="muted small">
    Know the site well? <Link to={to}>Fill in the full form instead</Link>.
  </p>
);
