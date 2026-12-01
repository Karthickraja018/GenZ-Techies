import { useState, type FormEvent } from "react";
import { patch, post, remove } from "../api";
import { useAction, useApi } from "../hooks";
import { useSession } from "../session";
import type { LlmKey, LlmKeyCheck, LlmModel, LlmProvider, LlmSetup } from "../types";
import { Badge, Busy, Card, Confirm, Empty, ErrorNote, Field, Load, Page, Table } from "../ui";

export default function AiProviders() {
  const setup = useApi<LlmSetup>("/api/llm");
  return (
    <Page
      title="AI providers"
      intro="API keys for the models that run tests and write findings. When a key reaches its limit, the next one takes over."
      actions={
        <button className="button" type="button" onClick={setup.reload}>
          Refresh status
        </button>
      }
    >
      <Load from={setup}>
        {(s) => (
          <>
            {!s.can_store && (
              <p className="note warn">
                Keys cannot be saved yet. Set <code translate="no">SECRET_KEY</code> to a long random value in{" "}
                <code translate="no">backend/.env</code> (or the server's environment) and restart the server. It encrypts
                the saved keys.
              </p>
            )}
            <div className="grid">
              {s.providers.map((p) => (
                <ProviderCard key={p.id} provider={p} canStore={s.can_store} reload={setup.reload} />
              ))}
            </div>
            <Models setup={s} />
          </>
        )}
      </Load>
    </Page>
  );
}

function ProviderCard({ provider, canStore, reload }: { provider: LlmProvider; canStore: boolean; reload: () => void }) {
  const { isOwner } = useSession();
  const [label, setLabel] = useState("");
  const [secret, setSecret] = useState("");
  const [result, setResult] = useState<LlmKeyCheck & { label: string }>();
  const adding = useAction();
  const action = useAction();

  const check = async (key: LlmKey) => {
    setResult(undefined);
    setResult({ ...(await post<LlmKeyCheck>(`/api/llm/keys/${key.id}/check`)), label: key.label });
    reload();
  };
  const add = (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    const form = e.currentTarget;
    adding.run(async () => {
      const added = await post<LlmKey>("/api/llm/keys", { provider: provider.id, label, api_key: secret.trim() });
      form.reset(); // so the emptied required field is not marked as invalid
      setLabel("");
      setSecret("");
      reload();
      await check(added);
    }, `${provider.name} key saved`);
  };

  return (
    <Card
      title={provider.name}
      aside={
        <a href={provider.key_url} target="_blank" rel="noreferrer">
          Get a {provider.name} key
        </a>
      }
    >
      {provider.keys.length === 0 ? (
        <Empty>No key yet. Add one to use the {provider.name} models.</Empty>
      ) : (
        <Table label={`${provider.name} API keys`} head={["Key, in the order tried", "Status", "Actions"]}>
          {provider.keys.map((k) => (
            <tr key={k.id ?? "server"}>
              <td>
                <strong>{k.label}</strong>
                <span className="muted small block">
                  {k.source === "server" ? "Set on the server; used after the keys saved here." : <code translate="no">{k.hint}</code>}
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
                      onClick={() => action.run(() => check(k))}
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
                          setResult(undefined);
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
      {result && (
        <p className={`note ${result.ok ? "ok" : "error"}`} role="status">
          {result.label}: {result.message}
          {result.available.length > 0 && result.missing.length > 0 && ` Not available to it: ${result.missing.join(", ")}.`}
        </p>
      )}
      {isOwner ? (
        <>
          <h3>Add a key</h3>
          <form className="form" onSubmit={add}>
            <Field label="Key name (optional)" hint="To tell your keys apart, for example the account it came from.">
              <input name="label" autoComplete="off" maxLength={60} value={label} onChange={(e) => setLabel(e.target.value)} />
            </Field>
            <Field
              label={`${provider.name} API key`}
              hint={`Stored encrypted and never shown again. Limits are counted per ${provider.limit_scope}, so another key adds capacity only if it comes from a different one.`}
            >
              <input
                name={`${provider.id}-api-key`}
                type="password"
                required
                minLength={10}
                maxLength={300}
                autoComplete="off"
                spellCheck={false}
                value={secret}
                onChange={(e) => setSecret(e.target.value)}
              />
            </Field>
            <ErrorNote message={adding.error} />
            <Busy className="button primary" busy={adding.busy} disabled={!canStore}>
              Add {provider.name} key
            </Busy>
          </form>
        </>
      ) : (
        <p className="muted">Only a workspace owner can add or change keys.</p>
      )}
    </Card>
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
      <span className="muted small block">
        {state.requests} {state.requests === 1 ? "request" : "requests"} since the server started
      </span>
      {state.last_error && (
        <details>
          <summary className="small">Last error</summary>
          <span className="muted small block">{state.last_error}</span>
        </details>
      )}
    </>
  );
}

function Models({ setup }: { setup: LlmSetup }) {
  const vision = setup.models.filter((m) => m.vision);
  const text = setup.models.filter((m) => !m.vision);
  const names = Object.fromEntries(setup.providers.map((p) => [p.id, p.name]));
  const table = (label: string, models: LlmModel[]) => (
    <Table label={label} head={["Model", "Provider", "Pace per key, per minute", "Availability"]}>
      {models.map((m) => (
        <tr key={m.lane}>
          <td>
            <code translate="no">{m.model}</code>
          </td>
          <td>{names[m.provider] ?? m.provider}</td>
          <td className="num">
            {m.rpm.toLocaleString()} requests, {m.tpm.toLocaleString()} tokens
          </td>
          <td>{m.ready ? <Badge value="done" label="ready" /> : <Badge value="pending" label="needs a key" />}</td>
        </tr>
      ))}
    </Table>
  );
  return (
    <Card title="Supported vision models" className="fill">
      <p className="muted">
        These models read the screenshot of each step. They are listed in order of preference: your keys are tried on a
        model before the next model is used.
      </p>
      {table("Supported vision models", vision)}
      {text.length > 0 && (
        <details>
          <summary>
            Text-only fallbacks ({text.length}), used when no vision model is free
          </summary>
          <p className="muted small">These decide from the page text, without seeing the screenshot.</p>
          {table("Text-only fallback models", text)}
        </details>
      )}
    </Card>
  );
}
