import { useState, type ClipboardEvent, type FormEvent } from "react";
import { useSearchParams } from "react-router";
import { patch, post, put, remove } from "../api";
import { notify } from "../feedback";
import { useAction, useApi } from "../hooks";
import { useSession } from "../session";
import type { LlmKey, LlmKeyCheck, LlmKind, LlmModel, LlmProvider, LlmSetup } from "../types";
import { Badge, Busy, Card, Confirm, Empty, ErrorNote, Field, Load, Page, Table, Tag } from "../ui";

const KINDS: { kind: LlmKind; title: string; label: string; none: string; about: string }[] = [
  {
    kind: "image",
    title: "Screenshots",
    label: "Primary provider for screenshots",
    none: "No primary: default order",
    about: "Requests with a screenshot: choosing steps, writing findings and checking them.",
  },
  {
    kind: "text",
    title: "Text analysis",
    label: "Primary provider for text analysis",
    none: "Any provider: default order",
    about: "Requests without a screenshot, such as drafting twins. The order below is the one used to group findings.",
  },
];
const TASKS: Record<string, string> = {
  decide: "choosing steps",
  analyse: "findings",
  verify: "screenshot checks",
  write: "grouping findings",
  persona: "twin drafts",
};
const SHOWN = 4; // stops of a route shown before the rest are folded away

const usable = (key: LlmKey) => key.enabled && key.readable && !!key.state && !key.state.invalid;
const plural = (n: number, word: string) => `${n} ${word}${n === 1 ? "" : "s"}`;

export default function AiProviders() {
  const setup = useApi<LlmSetup>("/api/llm");
  const [params, setParams] = useSearchParams();
  const select = (id: string) => setParams({ provider: id }, { replace: true });
  return (
    <Page
      title="AI providers"
      intro="Choose who reads the screenshots and who handles text. When a model is busy or failing, the next one takes over."
      actions={
        <button className="button" type="button" onClick={setup.reload}>
          Refresh status
        </button>
      }
    >
      <Load from={setup}>
        {(s) => {
          const current = s.providers.find((p) => p.id === params.get("provider")) ?? s.providers[0];
          return (
            <>
              {!s.can_store && (
                <p className="note warn">
                  Keys cannot be saved yet. Set <code translate="no">SECRET_KEY</code> to a long random value in{" "}
                  <code translate="no">backend/.env</code> (or the server's environment) and restart the server. It encrypts
                  the saved keys.
                </p>
              )}
              <Routing
                setup={s}
                reload={setup.reload}
                open={(id) => {
                  select(id);
                  document.getElementById("provider")?.scrollIntoView({ block: "start" });
                }}
              />
              <div className="providers fill" id="provider">
                <ProviderList setup={s} current={current.id} select={select} />
                {/* keyed, so a half-typed key never carries over to another provider */}
                <ProviderPanel
                  key={current.id}
                  provider={current}
                  models={s.models.filter((m) => m.provider === current.id)}
                  canStore={s.can_store}
                  reload={setup.reload}
                />
              </div>
            </>
          );
        }}
      </Load>
    </Page>
  );
}

/* ---------- which provider is tried first, and the route that follows from it ---------- */

function Routing({ setup, reload, open }: { setup: LlmSetup; reload: () => void; open: (provider: string) => void }) {
  const { isOwner } = useSession();
  const [draft, setDraft] = useState<Partial<Record<LlmKind, string>>>({});
  const saving = useAction();
  const saved = (kind: LlmKind) => setup.routing[kind] ?? "";
  const chosen = (kind: LlmKind) => draft[kind] ?? saved(kind);
  const changed = KINDS.some(({ kind }) => chosen(kind) !== saved(kind));
  const models = new Map(setup.models.map((m) => [m.lane, m]));
  const names = Object.fromEntries(setup.providers.map((p) => [p.id, p.name]));

  const save = (e: FormEvent) => {
    e.preventDefault();
    saving.run(async () => {
      await put("/api/llm/routing", { image: chosen("image") || null, text: chosen("text") || null });
      reload();
    }, "Primary providers saved");
  };

  return (
    <Card title="Order models are tried">
      <form className="form" onSubmit={save}>
        <div className="routes">
          {KINDS.map(({ kind, title, label, none, about }) => {
            const first = setup.providers.find((p) => p.id === chosen(kind));
            const stops = (setup.routes[kind][chosen(kind) || "default"] ?? [])
              .map((lane) => models.get(lane))
              .filter((m): m is LlmModel => !!m?.ready);
            return (
              <section key={kind} aria-label={title}>
                <Field label={label} hint={about}>
                  <select value={chosen(kind)} disabled={!isOwner} onChange={(e) => setDraft({ ...draft, [kind]: e.target.value })}>
                    <option value="">{none}</option>
                    {setup.providers
                      .filter((p) => kind === "text" || p.vision)
                      .map((p) => (
                        <option key={p.id} value={p.id}>
                          {p.name}
                          {p.keys.some(usable) ? "" : " (no key in use)"}
                        </option>
                      ))}
                  </select>
                </Field>
                {first && !stops.some((m) => m.provider === first.id) && (
                  <p className="note warn">
                    {first.name} has no key in use, so it is skipped.{" "}
                    <button type="button" className="link" onClick={() => open(first.id)}>
                      Set up {first.name}
                    </button>
                  </p>
                )}
                <Route title={title} kind={kind} stops={stops} names={names} />
              </section>
            );
          })}
        </div>
        <ErrorNote message={saving.error} />
        {isOwner ? (
          <div className="row">
            <Busy className="button primary" busy={saving.busy} disabled={!changed}>
              Save primary providers
            </Busy>
            <span className="muted small" role="status">
              {changed ? "Showing the new order. It applies once you save." : ""}
            </span>
          </div>
        ) : (
          <p className="muted">Only a workspace owner can change the primary providers.</p>
        )}
      </form>
    </Card>
  );
}

/** The models in the order they are tried, drawn as a planned route: the first stop is where requests go. */
function Route({ title, kind, stops, names }: { title: string; kind: LlmKind; stops: LlmModel[]; names: Record<string, string> }) {
  if (stops.length === 0) return <Empty>No model is ready. Add a key to a provider below.</Empty>;
  const stop = (m: LlmModel) => (
    <li key={m.lane}>
      <code translate="no">{m.model}</code>
      <span className="muted small">
        {names[m.provider]}
        {kind === "image" && !m.vision && ", cannot see the screenshot"}
      </span>
    </li>
  );
  const rest = stops.slice(SHOWN);
  return (
    <div>
      <ol className={rest.length ? "route lead continues" : "route lead"} aria-label={`${title}: order tried`}>
        {stops.slice(0, SHOWN).map(stop)}
      </ol>
      {rest.length > 0 && (
        <details>
          <summary>{plural(rest.length, "more backup")}</summary>
          <ol className="route" start={SHOWN + 1} aria-label={`${title}: further backups`}>
            {rest.map(stop)}
          </ol>
        </details>
      )}
    </div>
  );
}

/* ---------- providers: a list beside the one being set up ---------- */

function standing(provider: LlmProvider, modelCount: number): { value: string; label: string } {
  if (provider.keys.length === 0) return { value: "pending", label: "no key" };
  const live = provider.keys.filter(usable);
  if (live.length === 0) {
    return provider.keys.every((k) => !k.enabled) ? { value: "cancelled", label: "paused" } : { value: "failed", label: "check keys" };
  }
  const resting = live.every((k) => k.state!.resting.length >= modelCount);
  return resting ? { value: "abandoned", label: "resting" } : { value: "done", label: "ready" };
}

function ProviderList({ setup, current, select }: { setup: LlmSetup; current: string; select: (id: string) => void }) {
  return (
    <nav className="provider-list" aria-label="Providers">
      <ul>
        {setup.providers.map((p) => {
          const state = standing(p, setup.models.filter((m) => m.provider === p.id).length);
          const primaryFor = KINDS.filter(({ kind }) => setup.routing[kind] === p.id).map(({ title }) => title.toLowerCase());
          return (
            <li key={p.id}>
              <button type="button" aria-current={p.id === current ? "true" : undefined} onClick={() => select(p.id)}>
                <strong>{p.name}</strong>
                <Badge value={state.value} label={state.label} />
                <span className="muted small">{p.keys.length ? plural(p.keys.length, "key") : p.billing}</span>
                {primaryFor.length > 0 && <Tag>Primary for {primaryFor.join(" and ")}</Tag>}
              </button>
            </li>
          );
        })}
      </ul>
    </nav>
  );
}

function ProviderPanel({ provider, models, canStore, reload }: {
  provider: LlmProvider;
  models: LlmModel[];
  canStore: boolean;
  reload: () => void;
}) {
  const { isOwner } = useSession();
  const [results, setResults] = useState<(LlmKeyCheck & { label: string })[]>([]);
  const action = useAction();
  const live = provider.keys.filter(usable).length;
  const checkable = provider.keys.filter((k) => k.id && k.readable);

  /** One after another, showing each answer as it arrives. */
  const check = async (keys: LlmKey[]) => {
    setResults([]);
    const answers: (LlmKeyCheck & { label: string })[] = [];
    for (const key of keys) {
      answers.push({ ...(await post<LlmKeyCheck>(`/api/llm/keys/${key.id}/check`)), label: key.label });
      setResults([...answers]);
    }
    reload();
  };

  return (
    <Card
      title={provider.name}
      aside={
        <a href={provider.key_url} target="_blank" rel="noreferrer">
          Get a key from {provider.name}
        </a>
      }
    >
      <div className="row spread">
        <p className="muted">
          {provider.billing}{" "}
          {live > 1
            ? `${live} keys take turns. One that reaches its limit rests while the others carry on.`
            : live === 1
              ? "Add more keys and they take turns."
              : ""}
        </p>
        {isOwner && checkable.length > 1 && (
          <button type="button" className="button" disabled={action.busy} onClick={() => action.run(() => check(checkable))}>
            Check all keys
          </button>
        )}
      </div>
      {provider.keys.length === 0 ? (
        <p className="empty">
          <span>No key yet. Add one to use the {provider.name} models.</span>
        </p>
      ) : (
        <Table label={`${provider.name} API keys`} head={["Key", "Status", "Actions"]}>
          {provider.keys.map((k, i) => (
            <tr key={k.id ?? `server-${i}`}>
              <td>
                <strong>{k.label}</strong>
                <span className="muted small block">
                  {k.source === "server" ? (
                    "Set on the server; used when no saved key is free."
                  ) : (
                    <code translate="no">{k.hint}</code>
                  )}
                  {k.added_by && ` added by ${k.added_by}`}
                </span>
              </td>
              <td>
                <KeyStatus item={k} />
              </td>
              <td>
                {isOwner && k.id ? (
                  <span className="row">
                    <button
                      type="button"
                      className="button"
                      aria-label={`Check ${k.label}`}
                      disabled={action.busy || !k.readable}
                      onClick={() => action.run(() => check([k]))}
                    >
                      Check
                    </button>
                    <button
                      type="button"
                      className="button"
                      aria-label={`${k.enabled ? "Pause" : "Resume"} ${k.label}`}
                      disabled={action.busy}
                      onClick={() =>
                        action.run(async () => {
                          await patch(`/api/llm/keys/${k.id}`, { enabled: !k.enabled });
                          reload();
                        }, `${k.label} ${k.enabled ? "paused" : "resumed"}`)
                      }
                    >
                      {k.enabled ? "Pause" : "Resume"}
                    </button>
                    <Confirm
                      className="button danger"
                      label="Remove"
                      question={`Remove ${k.label}? The stored key is deleted.`}
                      yes="Yes, remove"
                      busy={action.busy}
                      onYes={() =>
                        action.run(async () => {
                          await remove(`/api/llm/keys/${k.id}`);
                          setResults([]);
                          reload();
                        }, `${k.label} was removed`)
                      }
                    />
                  </span>
                ) : (
                  <span className="muted small">{k.id ? "Owner only" : "Managed on the server"}</span>
                )}
              </td>
            </tr>
          ))}
        </Table>
      )}
      <ErrorNote message={action.error} />
      {results.length > 0 && (
        <div className={`note ${results.every((r) => r.ok) ? "ok" : "error"}`} role="status">
          {results.map((r, i) => (
            <span className="block" key={i}>
              {r.label}: {r.message}
              {r.available.length > 0 && r.missing.length > 0 && ` Not available to it: ${r.missing.join(", ")}.`}
            </span>
          ))}
        </div>
      )}
      {isOwner ? (
        <AddKeys
          provider={provider}
          canStore={canStore}
          added={async (keys) => {
            reload();
            await check(keys);
          }}
        />
      ) : (
        <p className="muted">Only a workspace owner can add or change keys.</p>
      )}
      <h3>Models</h3>
      <Table label={`${provider.name} models`} head={["Model", "Used for", "Pace per key, per minute", "Availability"]}>
        {models.map((m) => (
          <tr key={m.lane}>
            <td>
              <code className="nowrap" translate="no">
                {m.model}
              </code>
              <span className="muted small block">{m.vision ? "Reads screenshots" : "Text only"}</span>
            </td>
            <td className="small">{m.roles.map((r) => TASKS[r] ?? r).join(", ")}</td>
            <td className="num small">
              {m.rpm.toLocaleString()} requests, {m.tpm.toLocaleString()} tokens
            </td>
            <td>{m.ready ? <Badge value="done" label="ready" /> : <Badge value="pending" label="needs a key" />}</td>
          </tr>
        ))}
      </Table>
    </Card>
  );
}

const splitKeys = (text: string) => [...new Set(text.split(/[\s,;]+/).filter(Boolean))];

function AddKeys({ provider, canStore, added }: {
  provider: LlmProvider;
  canStore: boolean;
  added: (keys: LlmKey[]) => Promise<void>;
}) {
  const [label, setLabel] = useState("");
  const [text, setText] = useState("");
  const adding = useAction();
  const keys = splitKeys(text);

  // a one-line field would glue pasted lines into one long key, so line breaks become spaces first
  const paste = (e: ClipboardEvent<HTMLInputElement>) => {
    const pasted = e.clipboardData.getData("text");
    if (!/[\r\n]/.test(pasted.trim())) return;
    e.preventDefault();
    const { selectionStart, selectionEnd } = e.currentTarget;
    const before = text.slice(0, selectionStart ?? text.length);
    const after = text.slice(selectionEnd ?? text.length);
    setText(splitKeys(`${before} ${pasted} ${after}`).join(" "));
  };

  const add = (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    const form = e.currentTarget;
    adding.run(async () => {
      const saved: LlmKey[] = [];
      const refused: { key: string; why: string }[] = [];
      for (const [i, key] of keys.entries()) {
        const name = label && keys.length > 1 ? `${label.slice(0, 56)} ${i + 1}` : label;
        try {
          saved.push(await post<LlmKey>("/api/llm/keys", { provider: provider.id, label: name, api_key: key }));
        } catch (error) {
          const why = (error as Error).message;
          refused.push({ key, why: keys.length > 1 ? `Key ${i + 1} was not added: ${why}.` : why });
        }
      }
      form.reset(); // so the emptied required field is not marked as invalid
      setText(refused.map((r) => r.key).join(" ")); // what was not saved stays, to be corrected
      if (!refused.length) setLabel("");
      if (saved.length) {
        notify(saved.length === 1 ? `${provider.name} key saved` : `${saved.length} ${provider.name} keys saved`);
        await added(saved);
      }
      if (refused.length) throw new Error(refused.map((r) => r.why).join(" "));
    });
  };

  return (
    <>
      <h3>Add keys</h3>
      <form className="form" onSubmit={add}>
        <Field
          label={`New ${provider.name} API keys`}
          hint={`Paste one key, or several separated by commas, spaces or new lines. Stored encrypted and never shown again. Limits are counted per ${provider.limit_scope}, so another key adds capacity only if it comes from a different one.`}
        >
          <input
            name={`${provider.id}-api-key`}
            type="password"
            required
            minLength={10}
            autoComplete="off"
            spellCheck={false}
            value={text}
            onPaste={paste}
            onChange={(e) => setText(e.target.value)}
          />
        </Field>
        <Field
          label="Key name (optional)"
          hint="To tell your keys apart, for example the account they came from. Several keys are numbered."
        >
          <input name="label" autoComplete="off" maxLength={60} value={label} onChange={(e) => setLabel(e.target.value)} />
        </Field>
        <ErrorNote message={adding.error} />
        <Busy className="button primary" busy={adding.busy} disabled={!canStore}>
          {keys.length > 1 ? `Add ${keys.length} ${provider.name} keys` : `Add ${provider.name} key`}
        </Busy>
      </form>
    </>
  );
}

const wait = (seconds: number) => (seconds < 90 ? `${seconds} s` : `${Math.ceil(seconds / 60)} min`);

function KeyStatus({ item }: { item: LlmKey }) {
  const state = item.state;
  if (!item.readable || !state) {
    return (
      <>
        <Badge value="failed" label="unreadable" />
        <span className="muted small block">SECRET_KEY changed. Remove this key and add it again.</span>
      </>
    );
  }
  if (!item.enabled) return <Badge value="cancelled" label="paused" />;
  if (state.invalid) {
    return (
      <>
        <Badge value="failed" label="rejected" />
        <span className="muted small block">The provider does not accept this key.</span>
      </>
    );
  }
  return (
    <>
      {state.resting.length ? <Badge value="abandoned" label="resting" /> : <Badge value="done" label="ready" />}
      {state.resting.map((r) => (
        <span className="muted small block" key={r.model}>
          {r.model}: free again in {wait(r.seconds)}
        </span>
      ))}
      <span className="muted small block">{plural(state.requests, "request")} since the server started</span>
      {state.last_error && (
        <details>
          <summary className="small">Last error</summary>
          <span className="muted small block">{state.last_error}</span>
        </details>
      )}
    </>
  );
}
