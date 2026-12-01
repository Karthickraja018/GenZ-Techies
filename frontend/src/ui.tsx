import { cloneElement, useEffect, useId, useRef, useState, type ComponentProps, type ReactElement, type ReactNode } from "react";
import { Link } from "react-router";
import type { Loaded } from "./hooks";
import { Icon } from "./icons";

export function Page({ title, intro, actions, back, children }: {
  title: string;
  intro?: ReactNode;
  actions?: ReactNode;
  /** The screen one level up, so no screen is a dead end. */
  back?: { to: string; label: string };
  children: ReactNode;
}) {
  useEffect(() => {
    document.title = `${title} - PersonaPilot`;
  }, [title]);
  return (
    <>
      <header className="page-head">
        <div>
          {back && (
            <Link className="back" to={back.to}>
              <Icon name="back" size={16} />
              {back.label}
            </Link>
          )}
          <h1>{title}</h1>
          {intro && <p className="muted">{intro}</p>}
        </div>
        {actions && <div className="row">{actions}</div>}
      </header>
      <div className="page-body">{children}</div>
    </>
  );
}

export function Card({ title, aside, className, id, children }: {
  title?: ReactNode;
  aside?: ReactNode;
  className?: string;
  id?: string;
  children: ReactNode;
}) {
  return (
    <section className={className ? `card ${className}` : "card"} id={id}>
      {title && (
        <div className="card-head">
          <h2>{title}</h2>
          {aside}
        </div>
      )}
      {children}
    </section>
  );
}

export const ErrorNote = ({ message }: { message?: string }) =>
  message ? (
    <p className="note error" role="alert">
      {message}
    </p>
  ) : null;

export const Empty = ({ children }: { children: ReactNode }) => (
  <p className="empty fill">
    <span>{children}</span>
  </p>
);

/**
 * Loading, error and success states for one request. The placeholder appears only after 150 ms (CSS), so fast
 * answers do not flash; its text is in the page at once for screen readers and tests.
 */
export function Load<T>({ from, children, rows = 3 }: { from: Loaded<T>; children: (data: T) => ReactNode; rows?: number }) {
  const [retrying, setRetrying] = useState(false);
  useEffect(() => {
    if (!from.loading) setRetrying(false);
  }, [from.loading, from.error]);
  const retry = () => {
    setRetrying(true);
    from.reload();
  };
  return (
    <>
      {from.error && (
        <div className={`note ${from.data === undefined ? "error" : "warn"} load-error`} role="alert">
          <span className="grow">
            {from.data !== undefined && <span className="note-head">Showing the last loaded data.</span>}
            {from.error}
          </span>
          <button className="button" type="button" onClick={retry} aria-busy={retrying || undefined}>
            {!retrying && <Icon name="retry" size={16} />}
            Try again
          </button>
        </div>
      )}
      {from.loading && (
        <div className="loading" role="status">
          <span className="muted small loading-label">
            <span className="spinner" aria-hidden="true" />
            Loading…
          </span>
          {Array.from({ length: rows }, (_, i) => (
            <span key={i} className={`skeleton${i === rows - 1 && rows > 1 ? " short" : ""}`} aria-hidden="true" />
          ))}
        </div>
      )}
      {from.data !== undefined && children(from.data)}
    </>
  );
}

/** A button that shows a spinner while its action runs and keeps its label, so its name never changes. */
export function Busy({ busy, className = "button", disabled, children, ...rest }: ComponentProps<"button"> & { busy?: boolean }) {
  return (
    <button className={className} disabled={disabled || busy} aria-busy={busy || undefined} {...rest}>
      {children}
    </button>
  );
}

/**
 * An action that cannot be undone asks once, inline: the first press shows the question with a confirm and a
 * keep button, and focus moves to the confirm button. Escape or "keep" closes it.
 */
export function Confirm({ label, question, yes, no = "Keep it", busy, onYes, className = "button" }: {
  label: string;
  question: string;
  yes: string;
  no?: string;
  busy?: boolean;
  onYes: () => void;
  className?: string;
}) {
  const [open, setOpen] = useState(false);
  const yesRef = useRef<HTMLButtonElement>(null);
  const openerRef = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    if (open) yesRef.current?.focus();
  }, [open]);
  const close = () => {
    setOpen(false);
    requestAnimationFrame(() => openerRef.current?.focus());
  };
  if (!open) {
    return (
      <button ref={openerRef} type="button" className={className} disabled={busy} onClick={() => setOpen(true)}>
        {label}
      </button>
    );
  }
  return (
    <span className="confirm" role="group" aria-label={question} onKeyDown={(e) => e.key === "Escape" && close()}>
      <span>{question}</span>
      <Busy ref={yesRef} type="button" className="button danger solid" busy={busy} onClick={onYes}>
        {yes}
      </Busy>
      <button type="button" className="button" onClick={close}>
        {no}
      </button>
    </span>
  );
}

// Status is always an icon plus a word, never colour alone.
const TONES: Record<string, [tone: string, icon: string]> = {
  done: ["good", "✓"],
  completed: ["good", "✓"],
  accepted: ["good", "✓"],
  approved: ["good", "✓"],
  running: ["info", "▶"],
  analyzing: ["info", "▶"],
  queued: ["neutral", "…"],
  pending: ["neutral", "…"],
  abandoned: ["warning", "↩"],
  blocked: ["serious", "■"],
  rejected: ["neutral", "✕"],
  failed: ["critical", "✕"],
  cancelled: ["neutral", "✕"],
  error: ["critical", "!"],
  critical: ["critical", "▲▲"],
  high: ["serious", "▲"],
  medium: ["warning", "◆"],
  low: ["neutral", "▽"],
};

const tone = (value: string) => TONES[value]?.[0] ?? "neutral";

/** Parts of a whole as one bar. The counts are printed as badges below, so nothing depends on colour. */
export function Meter({ values, legend = true }: { values: Record<string, number>; legend?: boolean }) {
  const parts = Object.entries(values);
  return (
    <div>
      <div className="meter" aria-hidden="true">
        {parts
          .filter(([, n]) => n > 0)
          .map(([key, n]) => (
            <i key={key} className={`t-${tone(key)}`} style={{ flexGrow: n }} />
          ))}
      </div>
      {legend && (
        <div className="meter-key">
          {parts.map(([key, n]) => (
            <Badge key={key} value={key} label={`${n} ${key}`} />
          ))}
        </div>
      )}
    </div>
  );
}

/** One participant's route: its length is the steps taken, its end marker the outcome. Decorative beside text. */
export function Trace({ steps, max, outcome }: { steps: number; max: number; outcome: string | null }) {
  return (
    <span className="trace" aria-hidden="true">
      <span className="trace-line" style={{ width: `calc(${Math.min(1, steps / Math.max(1, max))} * (100% - 20px))` }} />
      <span className={`seg-end t-${tone(outcome ?? "running")}`} />
    </span>
  );
}

export function Badge({ value, label }: { value: string; label?: string }) {
  const [tone, icon] = TONES[value] ?? ["neutral", "•"];
  return (
    <span className={`badge ${tone}`}>
      <span aria-hidden="true">{icon}</span> {label ?? value}
    </span>
  );
}

export const Tag = ({ children }: { children: ReactNode }) => <span className="tag">{children}</span>;

export function Stat({ label, value, to, hint }: { label: string; value: ReactNode; to?: string; hint?: string }) {
  const body = (
    <>
      <span className="stat-label">{label}</span>
      <span className="stat-value">{value}</span>
      {hint && <span className="muted small">{hint}</span>}
    </>
  );
  return to ? (
    <Link className="stat" to={to}>
      {body}
    </Link>
  ) : (
    <div className="stat">{body}</div>
  );
}

/** One-series horizontal bars; the numbers are printed, so nothing depends on colour. */
export function Bars({ title, values }: { title: string; values: Record<string, number> }) {
  const max = Math.max(1, ...Object.values(values));
  return (
    <figure className="bars">
      <figcaption>{title}</figcaption>
      {Object.keys(values).length === 0 && <Empty>No data.</Empty>}
      {Object.entries(values).map(([name, n]) => (
        <div className="bar-row" key={name} title={`${name}: ${n}`}>
          <span>{name}</span>
          <span className="bar-track">
            <span className="bar" style={{ width: `${(n / max) * 100}%` }} />
          </span>
          <span className="num">{n}</span>
        </div>
      ))}
    </figure>
  );
}

export function Table({ head, children, label }: { head: ReactNode[]; children: ReactNode; label: string }) {
  return (
    <div className="table-scroll" tabIndex={0} role="region" aria-label={label}>
      <table>
        <thead>
          <tr>
            {head.map((h, i) => (
              <th key={i} scope="col">
                {h}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>{children}</tbody>
      </table>
    </div>
  );
}

/** A labelled control. The hint describes the control; it is not part of its name. */
export function Field({ label, hint, children }: {
  label: string;
  hint?: string;
  children: ReactElement<{ id?: string; "aria-describedby"?: string }>;
}) {
  const id = useId();
  return (
    <div className="field">
      <label htmlFor={id}>{label}</label>
      {cloneElement(children, { id, "aria-describedby": hint ? `${id}-hint` : undefined })}
      {hint && (
        <span id={`${id}-hint`} className="muted small">
          {hint}
        </span>
      )}
    </div>
  );
}

export function Screenshot({ src, alt }: { src?: string; alt: string }) {
  const [failed, setFailed] = useState(false);
  useEffect(() => setFailed(false), [src]);
  if (!src || failed) return <div className="shot missing">Screenshot not available{failed && ". The link may have expired: reload the page."}</div>;
  return (
    <a href={src} target="_blank" rel="noreferrer" className="shot">
      <img src={src} alt={alt} loading="lazy" decoding="async" width={1100} height={750} onError={() => setFailed(true)} />
    </a>
  );
}

export const when = (seconds: number | null | undefined) =>
  seconds ? new Date(seconds * 1000).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" }) : "-";

export const percent = (ratio: number | null | undefined) =>
  ratio === null || ratio === undefined ? "n/a" : `${Math.round(ratio * 100)}%`;

export const words = (id: string) => id.replace(/[_:]/g, " ");

export const isActive = (status?: string) => status === "queued" || status === "running" || status === "analyzing";
