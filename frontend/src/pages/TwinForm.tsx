import { useState, type FormEvent } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router";
import { patch, post } from "../api";
import { useAction, useApi } from "../hooks";
import type { Level, Twin, TwinProfile } from "../types";
import { Busy, Card, ErrorNote, Field, Load, Page } from "../ui";

const BLANK: TwinProfile = {
  name: "",
  description: "",
  experience_level: "intermediate",
  goals: { primary: "", secondary: [], success_conditions: [] },
  abilities: { technical_literacy: "medium", reading_ability: "medium", accessibility_needs: [], interaction: ["mouse", "keyboard"] },
  tendencies: { exploration: "medium", reading: "medium", error_recovery: "medium", patience: 50, decision_style: "" },
  browser: { viewport: { width: 1100, height: 750 }, zoom: 1, keyboard_only: false },
  limits: { max_steps: 30, max_same_action: 3 },
  preferences: {},
  constraints: {},
};

const lines = (text: string) => text.split("\n").map((l) => l.trim()).filter(Boolean);
const LEVELS: Level[] = ["low", "medium", "high"];

function TwinForm({ initial, submit, askReason, onSave }: {
  initial: TwinProfile;
  submit: string;
  askReason?: boolean;
  onSave: (profile: TwinProfile, reason: string) => Promise<void>;
}) {
  const [p, setP] = useState(initial);
  // list fields are edited as text, one item per line
  const [secondary, setSecondary] = useState(initial.goals.secondary.join("\n"));
  const [conditions, setConditions] = useState(initial.goals.success_conditions.join("\n"));
  const [needs, setNeeds] = useState(initial.abilities.accessibility_needs.join("\n"));
  const [reason, setReason] = useState("");
  const { busy, error, run } = useAction();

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

  const save = (e: FormEvent) => {
    e.preventDefault();
    run(() =>
      onSave(
        {
          ...p,
          goals: { ...p.goals, secondary: lines(secondary), success_conditions: lines(conditions) },
          abilities: { ...p.abilities, accessibility_needs: lines(needs) },
        },
        reason.trim(),
      ),
    );
  };

  return (
    <form onSubmit={save} className="stack fill">
      <div className="grid fill">
        <Card title="Identity and goals">
          <div className="form">
            <Field label="Name">
              <input required maxLength={80} value={p.name} onChange={(e) => setP({ ...p, name: e.target.value })} />
            </Field>
            <Field label="Description">
              <textarea maxLength={600} rows={2} value={p.description} onChange={(e) => setP({ ...p, description: e.target.value })} />
            </Field>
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
            <Field label="Primary goal">
              <textarea required maxLength={300} rows={2} value={p.goals.primary} onChange={(e) => part("goals", { primary: e.target.value })} />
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

function Generator({ onDraft }: { onDraft: (p: TwinProfile, model: string) => void }) {
  const [description, setDescription] = useState("");
  const { busy, error, run } = useAction();
  return (
    <Card title="Draft from a description (optional)">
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
        <Field label="Describe the person to simulate" hint="The LLM fills in the form below. Nothing is saved until you review it and press Create twin.">
          <textarea rows={3} minLength={10} maxLength={800} value={description} onChange={(e) => setDescription(e.target.value)} />
        </Field>
        <ErrorNote message={error} />
        <Busy busy={busy} disabled={description.trim().length < 10}>
          Draft profile
        </Busy>
        {busy && (
          <p className="muted small" role="status">
            Drafting… the LLM usually answers within 20 seconds.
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
  const [draft, setDraft] = useState<{ profile: TwinProfile; model: string; n: number }>();
  const form = (initial: TwinProfile) => (
    <TwinForm
      initial={initial}
      submit="Create twin"
      onSave={async (profile) => navigate(`/twins/${(await post<Twin>("/api/twins", { profile })).id}`)}
    />
  );
  return (
    <Page
      title={from ? "Duplicate twin" : "Create twin"}
      back={from ? { to: `/twins/${from}`, label: "Twin" } : { to: "/twins", label: "Digital twins" }}
      intro={from ? "The copy gets a new identity and starts with no history." : "Saved as version 1."}
    >
      {from ? (
        <Load from={source}>{(t) => form({ ...t.profile, name: `${t.profile.name} (copy)`.slice(0, 80) })}</Load>
      ) : (
        <>
          <Generator onDraft={(profile, model) => setDraft((d) => ({ profile, model, n: (d?.n ?? 0) + 1 }))} />
          {draft && (
            <p className="note warn" role="status">
              Draft written by {draft.model}. It is a starting point, not a validated profile: check every field before saving.
            </p>
          )}
          <div key={draft?.n ?? 0} className="stack fill">{form(draft ? { ...BLANK, ...draft.profile } : BLANK)}</div>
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
