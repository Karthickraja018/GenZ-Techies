import { useState, type FormEvent } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router";
import { patch, post } from "../api";
import { useAction, useApi } from "../hooks";
import { applySimple, COMFORT, DEVICES, PATIENCE, summary, toSimple, type Comfort, type Device, type Patience, type Simple } from "../twinSimple";
import { BLANK, DEFAULT_GOAL, TEMPLATES } from "../twinTemplates";
import type { Level, Twin, TwinProfile } from "../types";
import { Busy, Card, ErrorNote, Field, Load, Page, Tag } from "../ui";

const lines = (text: string) => text.split("\n").map((l) => l.trim()).filter(Boolean);
const LEVELS: Level[] = ["low", "medium", "high"];

function TwinForm({ initial, submit, askReason, advancedOpen, onSave }: {
  initial: TwinProfile;
  submit: string;
  askReason?: boolean;
  advancedOpen?: boolean;
  onSave: (profile: TwinProfile, reason: string) => Promise<void>;
}) {
  const [p, setP] = useState(initial);
  // list fields are edited as text, one item per line
  const [secondary, setSecondary] = useState(initial.goals.secondary.join("\n"));
  const [conditions, setConditions] = useState(initial.goals.success_conditions.join("\n"));
  const [needs, setNeeds] = useState(initial.abilities.accessibility_needs.join("\n"));
  const [reason, setReason] = useState("");
  const { busy, error, run } = useAction();

  /** The profile as it would be saved, with the text-edited lists parsed. */
  const current = (): TwinProfile => ({
    ...p,
    goals: { ...p.goals, primary: p.goals.primary.trim() || DEFAULT_GOAL, secondary: lines(secondary), success_conditions: lines(conditions) },
    abilities: { ...p.abilities, accessibility_needs: lines(needs) },
  });
  const simple = toSimple(current());
  const setSimple = (change: Partial<Simple>) => {
    const next = applySimple(current(), { ...simple, ...change });
    setP(next);
    setNeeds(next.abilities.accessibility_needs.join("\n"));
  };

  const part = <K extends "goals" | "abilities" | "tendencies" | "browser" | "limits">(
    key: K,
    change: Partial<TwinProfile[K]>,
  ) => setP((old) => ({ ...old, [key]: { ...old[key], ...change } }));

  const level = (label: string, value: Level, onChange: (v: Level) => void) => (
    <Field label={label}>
      <select value={value} onChange={(e) => onChange(e.target.value as Level)}>
        {LEVELS.map((l) => (
          <option key={l}>{l}</option>
        ))}
      </select>
    </Field>
  );
  const number = (label: string, value: number, min: number, max: number, onChange: (v: number) => void, step = 1, hint?: string) => (
    <Field label={label} hint={hint}>
      <input type="number" required value={value} min={min} max={max} step={step} onChange={(e) => onChange(Number(e.target.value))} />
    </Field>
  );
  const choice = <T extends string>(legend: string, name: string, value: T, options: Record<T, { label: string }>, onChange: (v: T) => void) => (
    <fieldset className="segmented">
      <legend>{legend}</legend>
      {(Object.keys(options) as T[]).map((k) => (
        <label key={k} className="check pick">
          <input type="radio" name={name} checked={value === k} onChange={() => onChange(k)} />
          {options[k].label}
        </label>
      ))}
    </fieldset>
  );

  const save = (e: FormEvent) => {
    e.preventDefault();
    run(() => onSave(current(), reason.trim()));
  };

  return (
    <form onSubmit={save} className="stack">
      <Card title="About this tester">
        <div className="form">
          <Field label="Name" hint="Anything that helps you recognise them, e.g. “Maria, retired teacher”.">
            <input required maxLength={80} value={p.name} onChange={(e) => setP({ ...p, name: e.target.value })} />
          </Field>
          <Field label="Who is this person? (optional)" hint="A sentence or two. The AI tester reads it before every step.">
            <textarea maxLength={600} rows={2} value={p.description} onChange={(e) => setP({ ...p, description: e.target.value })} />
          </Field>
          {choice<Comfort>("How comfortable are they with technology?", "comfort", simple.comfort, COMFORT, (comfort) => setSimple({ comfort }))}
          {choice<Device>("What device do they use?", "device", simple.device, DEVICES, (device) => setSimple({ device }))}
          <fieldset className="segmented">
            <legend>Do they need any of these?</legend>
            <label className="check pick">
              <input type="checkbox" checked={simple.largeText} onChange={(e) => setSimple({ largeText: e.target.checked })} />
              Large text (200% zoom)
            </label>
            <label className="check pick">
              <input type="checkbox" checked={simple.keyboardOnly} onChange={(e) => setSimple({ keyboardOnly: e.target.checked })} />
              Keyboard only, no mouse
            </label>
            <label className="check pick">
              <input type="checkbox" checked={simple.readsSlowly} onChange={(e) => setSimple({ readsSlowly: e.target.checked })} />
              Reads slowly
            </label>
          </fieldset>
          {choice<Patience>("How patient are they?", "patience", simple.patience, PATIENCE, (patience) => setSimple({ patience }))}
          <p className="note" role="status" aria-live="polite">
            {summary(current())}
          </p>
        </div>
      </Card>

      <details open={advancedOpen}>
        <summary>Advanced settings</summary>
        <div className="grid">
          <Card title="Identity and goals">
            <div className="form">
              <Field label="Experience level">
                <select
                  value={p.experience_level}
                  onChange={(e) => setP({ ...p, experience_level: e.target.value as TwinProfile["experience_level"] })}
                >
                  <option>beginner</option>
                  <option>intermediate</option>
                  <option>expert</option>
                </select>
              </Field>
              <Field label="Primary goal" hint="The journey gives the actual task. This is what the person cares about in general.">
                <textarea maxLength={300} rows={2} value={p.goals.primary} onChange={(e) => part("goals", { primary: e.target.value })} />
              </Field>
              <Field label="Secondary goals" hint="One per line, 8 at most">
                <textarea rows={2} value={secondary} onChange={(e) => setSecondary(e.target.value)} />
              </Field>
              <Field label="What counts as success for this person" hint="One per line. The journey's success check still decides the outcome.">
                <textarea rows={2} value={conditions} onChange={(e) => setConditions(e.target.value)} />
              </Field>
            </div>
          </Card>

          <Card title="Abilities and tendencies">
            <div className="form">
              {level("Technical literacy", p.abilities.technical_literacy, (v) => part("abilities", { technical_literacy: v }))}
              {level("Reading ability", p.abilities.reading_ability, (v) => part("abilities", { reading_ability: v }))}
              <Field label="Accessibility needs" hint="One per line. Only the browser settings change behaviour of the browser itself.">
                <textarea rows={2} value={needs} onChange={(e) => setNeeds(e.target.value)} />
              </Field>
              {level("Exploration", p.tendencies.exploration, (v) => part("tendencies", { exploration: v }))}
              {level("Reading", p.tendencies.reading, (v) => part("tendencies", { reading: v }))}
              {level("Error recovery", p.tendencies.error_recovery, (v) => part("tendencies", { error_recovery: v }))}
              <Field label={`Patience: ${p.tendencies.patience} of 100`} hint="Told to the LLM. It does not force abandonment; the step limit is enforced.">
                <input type="range" min={0} max={100} value={p.tendencies.patience} onChange={(e) => part("tendencies", { patience: Number(e.target.value) })} />
              </Field>
              <Field label="Decision style (optional)">
                <input maxLength={200} value={p.tendencies.decision_style} onChange={(e) => part("tendencies", { decision_style: e.target.value })} />
              </Field>
            </div>
          </Card>

          <Card title="Browser and limits">
            <div className="form">
              {number("Viewport width (px)", p.browser.viewport.width, 320, 1920, (v) => part("browser", { viewport: { ...p.browser.viewport, width: v } }))}
              {number("Viewport height (px)", p.browser.viewport.height, 480, 1200, (v) => part("browser", { viewport: { ...p.browser.viewport, height: v } }))}
              {number("Zoom", p.browser.zoom, 1, 3, (v) => part("browser", { zoom: v }), 0.05, "1 is 100%, 2 is 200%")}
              <label className="check">
                <input type="checkbox" checked={p.browser.keyboard_only} onChange={(e) => part("browser", { keyboard_only: e.target.checked })} />
                Keyboard only (clicks are done with focus and Enter)
              </label>
              {number("Maximum steps", p.limits.max_steps, 1, 60, (v) => part("limits", { max_steps: v }), 1, "Enforced by the runner")}
              {number("Stop after the same action repeats", p.limits.max_same_action, 2, 10, (v) => part("limits", { max_same_action: v }))}
            </div>
          </Card>
        </div>
      </details>

      <div className="action-bar">
        <ErrorNote message={error} />
        {askReason && (
          <Field label="Why are you changing it?" hint="Saved with the new version.">
            <input required maxLength={500} value={reason} onChange={(e) => setReason(e.target.value)} />
          </Field>
        )}
        <Busy className="button primary" busy={busy}>
          {submit}
        </Busy>
      </div>
    </form>
  );
}

/** Ready-made testers to start from. */
export function TemplateGallery({ onPick, chosen }: { onPick: (id: string, profile: TwinProfile) => void; chosen?: string }) {
  return (
    <ul className="picks templates" aria-label="Tester templates">
      {TEMPLATES.map((t) => (
        <li key={t.id}>
          <button
            type="button"
            className={`template${chosen === t.id ? " chosen" : ""}`}
            aria-pressed={chosen === t.id}
            onClick={() => onPick(t.id, structuredClone(t.profile))}
          >
            <strong>{t.title}</strong>
            <span className="muted small">{t.blurb}</span>
            <span className="row">
              {t.chips.map((c) => (
                <Tag key={c}>{c}</Tag>
              ))}
            </span>
          </button>
        </li>
      ))}
    </ul>
  );
}

const EXAMPLES = [
  "A retired teacher in her seventies who uses a tablet with large text and is wary of entering card details.",
  "A student who uses a screen reader's keyboard shortcuts and expects every button to have a clear label.",
  "A busy parent ordering on a phone with one hand, who gives up if checkout asks for an account.",
];

function Generator({ onDraft }: { onDraft: (p: TwinProfile, model: string) => void }) {
  const [description, setDescription] = useState("");
  const { busy, error, run } = useAction();
  return (
    <Card title="Or describe the person in your own words">
      <form
        className="form"
        onSubmit={(e) => {
          e.preventDefault();
          run(async () => {
            const result = await post<{ draft: TwinProfile; model: string }>("/api/twins/generate", { description });
            onDraft(result.draft, result.model);
          });
        }}
      >
        <Field label="Describe the person to simulate" hint="The AI fills in the form below. Nothing is saved until you review it and press Create tester.">
          <textarea rows={3} minLength={10} maxLength={800} value={description} onChange={(e) => setDescription(e.target.value)} />
        </Field>
        <div className="row" aria-label="Examples">
          <span className="muted small">Try:</span>
          {EXAMPLES.map((x, i) => (
            <button key={i} type="button" className="button sm" onClick={() => setDescription(x)}>
              Example {i + 1}
            </button>
          ))}
        </div>
        <ErrorNote message={error} />
        <Busy busy={busy} disabled={description.trim().length < 10}>
          Draft profile
        </Busy>
        {busy && (
          <p className="muted small" role="status">
            Drafting… the AI usually answers within 20 seconds.
          </p>
        )}
      </form>
    </Card>
  );
}

export function NewTwin() {
  const [params] = useSearchParams();
  const from = params.get("from");
  const source = useApi<Twin>(from ? `/api/twins/${from}` : null, undefined, true);
  const navigate = useNavigate();
  const [draft, setDraft] = useState<{ profile: TwinProfile; by: string; template?: string; n: number }>();
  const form = (initial: TwinProfile) => (
    <TwinForm
      initial={initial}
      submit="Create tester"
      onSave={async (profile) => navigate(`/twins/${(await post<Twin>("/api/twins", { profile })).id}`)}
    />
  );
  const use = (profile: TwinProfile, by: string, template?: string) => setDraft((d) => ({ profile, by, template, n: (d?.n ?? 0) + 1 }));
  return (
    <Page
      title={from ? "Duplicate twin" : "Create a tester"}
      back={from ? { to: `/twins/${from}`, label: "Twin" } : { to: "/twins", label: "Digital twins" }}
      intro={
        from
          ? "The copy gets a new identity and starts with no history."
          : "A tester (digital twin) is a simulated person who tries your site. Start from a template, describe someone, or answer a few questions."
      }
    >
      {from ? (
        <Load from={source}>{(t) => form({ ...t.profile, name: `${t.profile.name} (copy)`.slice(0, 80) })}</Load>
      ) : (
        <>
          <Card title="Start from a template">
            <TemplateGallery chosen={draft?.template} onPick={(id, profile) => use(profile, "template", id)} />
          </Card>
          <Generator onDraft={(profile, model) => use(profile, model)} />
          {draft && draft.by !== "template" && (
            <p className="note warn" role="status">
              Draft written by {draft.by}. It is a starting point, not a validated profile: check it before saving.
            </p>
          )}
          <div key={draft?.n ?? 0} className="stack">{form(draft ? { ...BLANK, ...draft.profile } : BLANK)}</div>
        </>
      )}
    </Page>
  );
}

export function EditTwin() {
  const { twinId } = useParams();
  const twin = useApi<Twin>(`/api/twins/${twinId}`, undefined, true);
  const navigate = useNavigate();
  return (
    <Page
      title="Edit twin"
      back={{ to: `/twins/${twinId}`, label: "Twin" }}
      intro="Saving adds a new version. Earlier versions and earlier runs do not change."
      actions={
        <Link className="button" to={`/twins/${twinId}`}>
          Cancel
        </Link>
      }
    >
      <Load from={twin}>
        {(t) => (
          <TwinForm
            initial={t.profile}
            submit={`Save as version ${t.current_version + 1}`}
            askReason
            advancedOpen
            onSave={async (profile, change_reason) => {
              await patch(`/api/twins/${t.id}`, { profile, change_reason, expected_version: t.current_version });
              navigate(`/twins/${t.id}?tab=versions`);
            }}
          />
        )}
      </Load>
    </Page>
  );
}
