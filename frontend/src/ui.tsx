import {
  cloneElement, useCallback, useEffect, useId, useRef, useState,
  type ComponentProps, type KeyboardEvent as ReactKeyboardEvent, type ReactElement, type ReactNode, type SyntheticEvent,
} from "react";
import { Link } from "react-router";
import type { Loaded } from "./hooks";
import { Icon } from "./icons";

/* ---------- page frame ---------- */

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
    <div className="page">
      <header className="page-head">
        <div className="page-title">
          {back && <Breadcrumb trail={[back]} />}
          <h1>{title}</h1>
          {intro && <p className="muted">{intro}</p>}
        </div>
        {actions && <div className="row page-actions">{actions}</div>}
      </header>
      <div className="page-body">{children}</div>
    </div>
  );
}

export function Breadcrumb({ trail }: { trail: { to: string; label: string }[] }) {
  return (
    <nav className="breadcrumb" aria-label="Breadcrumb">
      <ol>
        {trail.map((crumb, i) => (
          <li key={crumb.to}>
            {i > 0 && <Icon name="chevron-right" size={14} />}
            <Link to={crumb.to}>
              {i === 0 && <Icon name="back" size={14} />}
              {crumb.label}
            </Link>
          </li>
        ))}
      </ol>
    </nav>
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

/* ---------- messages and states ---------- */

export const ErrorNote = ({ message }: { message?: string }) =>
  message ? (
    <p className="note error" role="alert">
      {message}
    </p>
  ) : null;

/** An empty list or panel: say what is missing and what to do about it. */
export const Empty = ({ title, children }: { title?: ReactNode; children: ReactNode }) => (
  <p className="empty">
    {title && <span className="empty-title">{title}</span>}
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
            {!retrying && <Icon name="retry" />}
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

/* ---------- actions ---------- */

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
      <Busy ref={yesRef} type="button" className="button sm danger solid" busy={busy} onClick={onYes}>
        {yes}
      </Busy>
      <button type="button" className="button sm" onClick={close}>
        {no}
      </button>
    </span>
  );
}

/** A button that shows only an icon. Its label is its accessible name and also appears as a tooltip. */
export function IconButton({ label, icon, sm, className, ...rest }: Omit<ComponentProps<"button">, "children"> & { label: string; icon: string; sm?: boolean }) {
  return (
    <Tooltip label={label}>
      <button type="button" aria-label={label} className={`icon-button${sm ? " sm" : ""}${className ? ` ${className}` : ""}`} {...rest}>
        <Icon name={icon} />
      </button>
    </Tooltip>
  );
}

/**
 * A short name for a control, shown on hover and keyboard focus (and dismissed with Escape). It repeats the
 * control's own accessible name, so it is hidden from assistive technology. Placed with `position: fixed`, so a
 * scrolling or clipping parent (the sidebar) never cuts it off.
 */
export function Tooltip({ label, side = "bottom", disabled, children }: { label: string; side?: "right" | "bottom"; disabled?: boolean; children: ReactNode }) {
  const [at, setAt] = useState<{ left: number; top: number }>();
  const show = (e: SyntheticEvent) => {
    const target = (e.currentTarget as HTMLElement).firstElementChild;
    if (disabled || !target) return;
    const r = target.getBoundingClientRect();
    setAt(side === "right" ? { left: r.right + 8, top: r.top + r.height / 2 } : { left: r.left + r.width / 2, top: r.bottom + 6 });
  };
  const hide = () => setAt(undefined);
  return (
    <span
      className="contents"
      onMouseEnter={show}
      onMouseLeave={hide}
      onFocus={show}
      onBlur={hide}
      onKeyDown={(e) => e.key === "Escape" && hide()}
    >
      {children}
      {at && !disabled && (
        <span className="tooltip" aria-hidden="true" style={{ left: at.left, top: at.top, transform: side === "right" ? "translateY(-50%)" : "translateX(-50%)" }}>
          {label}
        </span>
      )}
    </span>
  );
}

export interface MenuItem {
  label: string;
  to?: string;
  onSelect?: () => void;
}

/** The "more actions" menu of a row or card: links and commands that already exist elsewhere, one press closer. */
export function ActionMenu({ label, items }: { label: string; items: MenuItem[] }) {
  const [at, setAt] = useState<{ right: number; top?: number; bottom?: number }>();
  const button = useRef<HTMLButtonElement>(null);
  const menu = useRef<HTMLDivElement>(null);
  const open = !!at;
  const close = useCallback((refocus = false) => {
    setAt(undefined);
    if (refocus) button.current?.focus();
  }, []);

  const toggle = () => {
    if (open) return close();
    const r = button.current!.getBoundingClientRect();
    const height = items.length * 32 + 10;
    const flip = r.bottom + height + 8 > window.innerHeight && r.top > height;
    setAt({ right: Math.max(8, window.innerWidth - r.right), ...(flip ? { bottom: window.innerHeight - r.top + 4 } : { top: r.bottom + 4 }) });
  };

  useEffect(() => {
    if (!open) return;
    menu.current?.querySelector<HTMLElement>('[role="menuitem"]')?.focus({ preventScroll: true });
    const away = (e: PointerEvent) => {
      const inside = (n: HTMLElement | null) => n?.contains(e.target as Node);
      if (!inside(menu.current) && !inside(button.current)) close();
    };
    const leave = () => close();
    document.addEventListener("pointerdown", away);
    window.addEventListener("resize", leave);
    window.addEventListener("scroll", leave, true);
    return () => {
      document.removeEventListener("pointerdown", away);
      window.removeEventListener("resize", leave);
      window.removeEventListener("scroll", leave, true);
    };
  }, [open, close]);

  const move = (to: number | "first" | "last") => {
    const els = [...(menu.current?.querySelectorAll<HTMLElement>('[role="menuitem"]') ?? [])];
    const i = els.indexOf(document.activeElement as HTMLElement);
    els[to === "first" ? 0 : to === "last" ? els.length - 1 : (i + to + els.length) % els.length]?.focus();
  };
  const key = (e: ReactKeyboardEvent) => {
    const act: Record<string, () => void> = {
      ArrowDown: () => move(1),
      ArrowUp: () => move(-1),
      Home: () => move("first"),
      End: () => move("last"),
      Escape: () => close(true),
      Tab: () => close(),
    };
    if (act[e.key]) {
      if (e.key !== "Tab") e.preventDefault();
      act[e.key]();
    }
  };

  return (
    <>
      <button ref={button} type="button" className="icon-button sm" aria-label={label} aria-haspopup="menu" aria-expanded={open} onClick={toggle}>
        <Icon name="more" />
      </button>
      {open && (
        <div ref={menu} className="menu" role="menu" aria-label={label} style={at} onKeyDown={key}>
          {items.map((item) =>
            item.to ? (
              <Link key={item.label} to={item.to} role="menuitem" tabIndex={-1} onClick={() => close()}>
                {item.label}
              </Link>
            ) : (
              <button
                key={item.label}
                type="button"
                role="menuitem"
                tabIndex={-1}
                onClick={() => {
                  close();
                  item.onSelect?.();
                }}
              >
                {item.label}
              </button>
            ),
          )}
        </div>
      )}
    </>
  );
}

/** Switches between sections of one screen. Each tab is a toggle button, so it works without arrow-key handling. */
export function Tabs<T extends string>({ label, value, onChange, items }: {
  label: string;
  value: T;
  onChange: (value: T) => void;
  items: readonly (readonly [T, ReactNode])[];
}) {
  return (
    <div className="tabs" role="group" aria-label={label}>
      {items.map(([key, text]) => (
        <button key={key} type="button" aria-pressed={key === value} onClick={() => onChange(key)}>
          {text}
        </button>
      ))}
    </div>
  );
}

/* ---------- status ---------- */

// Status is always an icon plus a word, never colour alone. Each state has its own icon shape.
const TONES: Record<string, [tone: string, icon: string]> = {
  done: ["success", "circle-check"],
  completed: ["success", "circle-check"],
  accepted: ["success", "circle-check"],
  approved: ["success", "circle-check"],
  resolved: ["success", "circle-check"],
  running: ["info", "circle-play"],
  analyzing: ["info", "circle-play"],
  queued: ["neutral", "clock"],
  pending: ["neutral", "clock"],
  abandoned: ["warning", "undo"],
  blocked: ["serious", "ban"],
  rejected: ["neutral", "circle-x"],
  cancelled: ["neutral", "circle-x"],
  failed: ["danger", "circle-x"],
  error: ["danger", "circle-alert"],
  critical: ["danger", "chevrons-up"],
  high: ["serious", "chevron-up"],
  medium: ["warning", "minus"],
  low: ["neutral", "chevron-down"],
};

export const toneOf = (value: string) => TONES[value]?.[0] ?? "neutral";
export const iconOf = (value: string) => TONES[value]?.[1] ?? "dot";

export function Badge({ value, label }: { value: string; label?: string }) {
  return (
    <span className={`badge t-${toneOf(value)}`}>
      <Icon name={iconOf(value)} size={12} />
      <span className="badge-label">{label ?? value}</span>
    </span>
  );
}

export const Tag = ({ children }: { children: ReactNode }) => <span className="tag">{children}</span>;

/** Parts of a whole as one bar. The counts are printed as badges below, so nothing depends on colour. */
export function Meter({ values, legend = true, large }: { values: Record<string, number>; legend?: boolean; large?: boolean }) {
  const parts = Object.entries(values);
  return (
    <div>
      <div className={large ? "meter lg" : "meter"} aria-hidden="true">
        {parts
          .filter(([, n]) => n > 0)
          .map(([key, n]) => (
            <i key={key} className={`t-${toneOf(key)}`} data-hatched={key === "error" || undefined} style={{ flexGrow: n }} />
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
      <span className={`seg-end t-${toneOf(outcome ?? "running")}`} />
    </span>
  );
}

/* ---------- numbers ---------- */

/** A key figure. With `to` the whole card is a link to where the figure comes from. */
export function Stat({ label, value, to, hint }: { label: string; value: ReactNode; to?: string; hint?: ReactNode }) {
  const body = (
    <>
      <span className="stat-label">{label}</span>
      <span className="stat-value">{value}</span>
      {hint && <span className="stat-hint">{hint}</span>}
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

/**
 * Horizontal bars, one row per value. The numbers are printed, so nothing depends on colour. With `toned` each
 * row takes the colour and icon of its status (severity, review state); without it all rows are neutral.
 */
export function Bars({ title, values, toned }: { title: string; values: Record<string, number>; toned?: boolean }) {
  const max = Math.max(1, ...Object.values(values));
  return (
    <figure className="bars">
      <figcaption>{title}</figcaption>
      {Object.keys(values).length === 0 && <Empty>No data.</Empty>}
      {Object.entries(values).map(([name, n]) => (
        <div className={`bar-row${toned ? ` t-${toneOf(name)}` : ""}`} key={name} title={`${name}: ${n}`}>
          <span className="bar-label">
            {toned && <Icon name={iconOf(name)} size={14} />}
            <span className="cap">{name}</span>
          </span>
          <span className="bar-track">
            <span className="bar" style={{ width: `${(n / max) * 100}%` }} />
          </span>
          <span className="num">{n}</span>
        </div>
      ))}
    </figure>
  );
}

/* ---------- tables and lists ---------- */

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

export interface Paging {
  page: number;
  pages: number;
  total: number;
  size: number;
  setPage: (page: number) => void;
}

/** Cuts a long list into pages. `resetKey` returns to the first page when the filters that made the list change. */
export function usePaging<T>(items: T[], size: number, resetKey = ""): Paging & { items: T[] } {
  const [page, setPage] = useState(0);
  useEffect(() => setPage(0), [resetKey]);
  const pages = Math.max(1, Math.ceil(items.length / size));
  const at = Math.min(page, pages - 1);
  return { items: items.slice(at * size, (at + 1) * size), page: at, pages, total: items.length, size, setPage };
}

export function Pagination({ paging, label }: { paging: Paging; label: string }) {
  if (paging.pages <= 1) return null;
  const from = paging.page * paging.size + 1;
  const to = Math.min(paging.total, from + paging.size - 1);
  return (
    <nav className="pagination" aria-label={label}>
      <span>
        Showing {from}–{to} of {paging.total}
      </span>
      <span className="row">
        <button type="button" className="button sm" disabled={paging.page === 0} onClick={() => paging.setPage(paging.page - 1)}>
          Previous
        </button>
        <span className="small num">
          Page {paging.page + 1} of {paging.pages}
        </span>
        <button type="button" className="button sm" disabled={paging.page >= paging.pages - 1} onClick={() => paging.setPage(paging.page + 1)}>
          Next
        </button>
      </span>
    </nav>
  );
}

/* ---------- forms ---------- */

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
        <span id={`${id}-hint`} className="hint">
          {hint}
        </span>
      )}
    </div>
  );
}

/* ---------- evidence ---------- */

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

/* ---------- formatting ---------- */

export const when = (seconds: number | null | undefined) =>
  seconds ? new Date(seconds * 1000).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" }) : "-";

export const percent = (ratio: number | null | undefined) =>
  ratio === null || ratio === undefined ? "n/a" : `${Math.round(ratio * 100)}%`;

export const words = (id: string) => id.replace(/[_:]/g, " ");

export const isActive = (status?: string) => status === "queued" || status === "running" || status === "analyzing";
