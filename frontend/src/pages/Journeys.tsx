import { useState, type FormEvent } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router";
import { patch, post } from "../api";
import { useAction, useApi } from "../hooks";
import { useSession } from "../session";
import type { Application, JourneyDef } from "../types";
import { Busy, Card, Empty, ErrorNote, Field, Load, Page, Tag, when } from "../ui";
import { LatestRuns } from "./Runs";
import { AdvancedLink, JourneyWizard } from "../components/JourneyWizard";

export function Journeys() {
  const { canWrite } = useSession();
  const [inactive, setInactive] = useState(false);
  const journeys = useApi<JourneyDef[]>(`/api/journeys?include_inactive=${inactive}`);
  const apps = useApi<Application[]>("/api/applications?include_archived=true");
  const [flat, setFlat] = useState(false);
  const [search, setSearch] = useState("");
  const appName = (id: string) => (id === "demo-shop" ? "Built-in demo shop" : apps.data?.find((a) => a.id === id)?.name ?? id);
  return (
    <Page
      title="Journeys"
      intro="What participants try to achieve, where they start, and how success is checked."
      actions={
        canWrite && (
          <Link className="button primary" to="/journeys/new">
            Create journey
          </Link>
        )
      }
    >
      <div className="filters">
        <label className="check">
          <input type="checkbox" role="switch" checked={inactive} onChange={(e) => setInactive(e.target.checked)} /> Show inactive journeys
        </label>
        <label className="check">
          <input type="checkbox" role="switch" checked={!flat} onChange={(e) => setFlat(!e.target.checked)} /> Group by application
        </label>
        <label>
          Search{" "}
          <input type="search" value={search} onChange={(e) => setSearch(e.target.value)} placeholder="Name or goal" />
        </label>
        {journeys.data && <p className="muted small count">{journeys.data.length} journeys</p>}
      </div>
      <Load from={journeys}>
        {(all) => {
          const term = search.trim().toLowerCase();
          const rows = all.filter((j) => !term || `${j.name} ${j.goal}`.toLowerCase().includes(term));
          const card = (j: JourneyDef) => (
            <Card key={j.id} className="entry" title={<Link to={`/journeys/${j.id}`}>{j.name}</Link>}>
              <p className="row">
                <Tag>{j.source === "builtin" ? "built in" : `version ${j.version}`}</Tag>
                {flat && <Tag>{appName(j.application_id)}</Tag>}
                {!j.active && <Tag>inactive</Tag>}
              </p>
              <p>{j.goal}</p>
              <p className="meta">
                Starts at {j.start_path || "/"}; success when the URL contains <code>{j.success.url_contains}</code>
                {j.success.text_contains && <> and the page shows "{j.success.text_contains}"</>}
                {j.success.js && " and the page condition holds"}.
              </p>
            </Card>
          );
          if (rows.length === 0) return <Empty>No journeys match.</Empty>;
          if (flat) return <div className="grid">{rows.map(card)}</div>;
          const groups = new Map<string, JourneyDef[]>();
          for (const j of rows) groups.set(j.application_id, [...(groups.get(j.application_id) ?? []), j]);
          const archived = (id: string) => !!apps.data?.find((a) => a.id === id)?.archived;
          const ids = [...groups.keys()].sort(
            (a, b) =>
              Number(b === "demo-shop") - Number(a === "demo-shop") ||
              Number(archived(a)) - Number(archived(b)) ||
              appName(a).localeCompare(appName(b)),
          );
          return (
            <>
              {ids.map((id) => {
                const list = groups.get(id)!;
                const envs = apps.data?.find((a) => a.id === id)?.environments.length;
                return (
                  <details key={id} className="group" open={!archived(id)}>
                    <summary>
                      <strong>{appName(id)}</strong>
                      <span className="muted small">
                        {" "}
                        {list.length} {list.length === 1 ? "journey" : "journeys"}
                        {envs !== undefined && `, ${envs} ${envs === 1 ? "environment" : "environments"}`}
                        {archived(id) && ", archived"}
                      </span>
                    </summary>
                    <div className="grid">{list.map(card)}</div>
                  </details>
                );
              })}
            </>
          );
        }}
      </Load>
      <LatestRuns />
    </Page>
  );
}

export function JourneyDetail() {
  const { journeyId } = useParams();
  const { canWrite } = useSession();
  const journey = useApi<JourneyDef>(`/api/journeys/${journeyId}`);
  const action = useAction();
  const navigate = useNavigate();
  return (
    <Page
      title={journey.data?.name ?? "Journey"}
      back={{ to: "/journeys", label: "Journeys" }}
      actions={
        canWrite &&
        journey.data && (
          <>
            {journey.data.source === "custom" && (
              <Link className="button" to={`/journeys/${journeyId}/edit`}>
                Edit (new version)
              </Link>
            )}
            {journey.data.source === "custom" && (
              <button
                className="button"
                disabled={action.busy}
                onClick={() => action.run(async () => navigate(`/journeys/${(await post<JourneyDef>(`/api/journeys/${journeyId}/duplicate`)).id}`))}
              >
                Duplicate
              </button>
            )}
            {journey.data.source === "custom" && (
              <button
                className="button"
                disabled={action.busy}
                onClick={() => action.run(async () => {
                  await post(`/api/journeys/${journeyId}/status`, { active: !journey.data!.active });
                  journey.reload();
                })}
              >
                {journey.data.active ? "Deactivate" : "Activate"}
              </button>
            )}
          </>
        )
      }
    >
      <ErrorNote message={action.error} />
      <Load from={journey}>
        {(j) => (
          <>
            {!j.active && <p className="note warn">Inactive: it cannot be chosen for new runs. Earlier runs keep their copy.</p>}
            <div className="split">
            <Card title="Definition">
              <ol className="flow" aria-label="What a participant does">
                <li>
                  <span className="flow-title">Start</span>
                  <span>
                    Participants open <code>{j.start_path || "/"}</code>
                  </span>
                </li>
                <li>
                  <span className="flow-title">Goal</span>
                  <span>{j.goal}</span>
                </li>
                <li>
                  <span className="flow-title">Success</span>
                  <span>
                    URL contains <code>{j.success.url_contains}</code>
                    {j.success.text_contains && <>; page text contains "{j.success.text_contains}"</>}
                    {j.success.selector && <>; element <code>{j.success.selector}</code> exists</>}
                    {j.success.js && "; built-in page condition"}
                  </span>
                </li>
              </ol>
              <h3>Configuration</h3>
              <dl className="facts">
                <dt>Test data</dt>
                <dd>{Object.keys(j.test_data ?? {}).length ? Object.keys(j.test_data).join(", ") : "none"}</dd>
                <dt>Step limit</dt>
                <dd>{j.max_steps} (enforced, together with each participant's own limit)</dd>
                <dt>Expected pages</dt>
                <dd>{j.expected_max_pages ?? "not set (no excessive-steps check)"}</dd>
              </dl>
            </Card>
            <Card title="Version history">
              <ul className="list">
                {[...(j.history ?? [])].reverse().map((h) => (
                  <li key={h.version}>
                    <strong>Version {h.version}</strong>
                    <span className="muted small">
                      {h.created_at ? when(h.created_at) : ""} {h.created_by && `by ${h.created_by}`}
                    </span>
                    <span>{h.change_reason}</span>
                  </li>
                ))}
              </ul>
            </Card>
            </div>
            <LatestRuns title="Latest runs of this journey" only={(r) => r.request.journey === j.id} />
          </>
        )}
      </Load>
    </Page>
  );
}

interface Draft {
  name: string;
  application_id: string;
  goal: string;
  start_path: string;
  url_contains: string;
  text_contains: string;
  selector: string;
  test_data: string;
  max_steps: number;
  expected_max_pages: string;
}

const toData = (text: string) =>
  Object.fromEntries(
    text
      .split("\n")
      .map((l) => l.split("="))
      .filter((p) => p.length >= 2 && p[0].trim())
      .map(([k, ...v]) => [k.trim(), v.join("=").trim()]),
  );

export function JourneyEditor() {
  const { journeyId } = useParams();
  const [params] = useSearchParams();
  const existing = useApi<JourneyDef>(journeyId ? `/api/journeys/${journeyId}` : null, undefined, true);
  const apps = useApi<Application[]>("/api/applications");
  const navigate = useNavigate();
  const manual = params.get("form") === "1";
  const formLink = `/journeys/new?${new URLSearchParams({ ...(params.get("application") ? { application: params.get("application")! } : {}), form: "1" })}`;
  return (
    <Page
      title={journeyId ? "Edit journey" : "Create journey"}
      intro={
        journeyId
          ? "Saving adds a version; runs keep the version they used."
          : manual
            ? undefined
            : "A journey is the task testers try to complete. Describe it in plain words: we look at the site and draft the details for you to check."
      }
      back={journeyId ? { to: `/journeys/${journeyId}`, label: "Journey" } : { to: "/journeys", label: "Journeys" }}
    >
      {journeyId ? (
        <Load from={existing}>{(j) => <JourneyForm apps={apps.data ?? []} journey={j} />}</Load>
      ) : (
        <Load from={apps}>
          {(list) =>
            list.length === 0 ? (
              <Empty>
                Register an application first: custom journeys run against your own environments. <Link to="/applications/new">Register an application</Link>
              </Empty>
            ) : manual ? (
              <JourneyForm apps={list} initialApp={params.get("application") ?? list[0].id} />
            ) : (
              <>
                <JourneyWizard apps={list} initialApp={params.get("application") ?? list[0].id} onSaved={(j) => navigate(`/journeys/${j.id}`)} />
                <AdvancedLink to={formLink} />
              </>
            )
          }
        </Load>
      )}
    </Page>
  );
}

function JourneyForm({ apps, journey, initialApp }: { apps: Application[]; journey?: JourneyDef; initialApp?: string }) {
  const [d, setD] = useState<Draft>({
    name: journey?.name ?? "",
    application_id: journey?.application_id ?? initialApp ?? "",
    goal: journey?.goal ?? "",
    start_path: journey?.start_path ?? "",
    url_contains: journey?.success.url_contains ?? "",
    text_contains: journey?.success.text_contains ?? "",
    selector: journey?.success.selector ?? "",
    test_data: Object.entries(journey?.test_data ?? {}).map(([k, v]) => `${k}=${v}`).join("\n"),
    max_steps: journey?.max_steps ?? 30,
    expected_max_pages: journey?.expected_max_pages ? String(journey.expected_max_pages) : "",
  });
  const [reason, setReason] = useState("");
  const { busy, error, run } = useAction();
  const navigate = useNavigate();
  const set = (key: keyof Draft) => (e: { target: { value: string } }) => setD({ ...d, [key]: e.target.value });
  const save = (e: FormEvent) => {
    e.preventDefault();
    run(async () => {
      const body = {
        name: d.name,
        application_id: d.application_id,
        goal: d.goal,
        start_path: d.start_path,
        success: { url_contains: d.url_contains, text_contains: d.text_contains, selector: d.selector },
        test_data: toData(d.test_data),
        max_steps: Number(d.max_steps),
        expected_max_pages: d.expected_max_pages ? Number(d.expected_max_pages) : null,
      };
      const saved = journey
        ? await patch<JourneyDef>(`/api/journeys/${journey.id}`, { ...body, change_reason: reason, expected_version: journey.version })
        : await post<JourneyDef>("/api/journeys", body);
      navigate(`/journeys/${saved.id}`);
    });
  };
  return (
    <form onSubmit={save} className="stack">
      <div className="grid">
        <Card title="What and where">
          <div className="form">
            <Field label="Name">
              <input required maxLength={80} value={d.name} onChange={set("name")} />
            </Field>
            <Field label="Application">
              <select value={d.application_id} disabled={!!journey} onChange={set("application_id")}>
                {apps.map((a) => (
                  <option key={a.id} value={a.id}>
                    {a.name}
                  </option>
                ))}
              </select>
            </Field>
            <Field label="Goal, in the participant's words" hint="Given to every participant as their task.">
              <textarea required minLength={5} maxLength={500} rows={3} value={d.goal} onChange={set("goal")} />
            </Field>
            <Field label="Start path" hint="Relative to the environment's base URL, e.g. login or shop/cart. Empty for the home page.">
              <input maxLength={300} value={d.start_path} onChange={set("start_path")} />
            </Field>
            <Field label="Test data" hint="One per line: key=value. Use test accounts only. Values are stored as plain text and sent to the AI model with every decision, together with screenshots and page text.">
              <textarea rows={4} value={d.test_data} onChange={set("test_data")} />
            </Field>
          </div>
        </Card>
        <Card title="Success and limits">
          <div className="form">
            <Field label="The URL contains" hint="Required. Completion is accepted only when every condition holds.">
              <input required maxLength={200} value={d.url_contains} onChange={set("url_contains")} />
            </Field>
            <Field label="The page shows this text (optional)">
              <input maxLength={200} value={d.text_contains} onChange={set("text_contains")} />
            </Field>
            <Field label="This element exists (optional CSS selector)">
              <input maxLength={200} value={d.selector} onChange={set("selector")} />
            </Field>
            <Field label="Step limit" hint="Hard limit, enforced by the runner.">
              <input type="number" min={1} max={60} required value={d.max_steps} onChange={set("max_steps")} />
            </Field>
            <Field label="Expected pages at most (optional)" hint="Enables the excessive-steps check.">
              <input type="number" min={1} max={50} value={d.expected_max_pages} onChange={set("expected_max_pages")} />
            </Field>
          </div>
        </Card>
      </div>
      <div className="action-bar">
        <ErrorNote message={error} />
        {journey && (
          <Field label="Why are you changing it?">
            <input required maxLength={300} value={reason} onChange={(e) => setReason(e.target.value)} />
          </Field>
        )}
        <Busy className="button primary" busy={busy}>
          {journey ? `Save as version ${journey.version + 1}` : "Create journey"}
        </Busy>
      </div>
    </form>
  );
}
