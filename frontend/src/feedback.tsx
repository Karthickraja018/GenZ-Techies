// Feedback that is not tied to one form: confirmations after a write, crashes of a screen, lost connection.
import { Component, useEffect, useState, useSyncExternalStore, type ErrorInfo, type ReactNode } from "react";
import { Icon } from "./icons";

/* ---------- toasts: short confirmations after a successful write ---------- */

interface Toast {
  id: number;
  text: string;
}
let toasts: Toast[] = [];
let nextId = 1;
const listeners = new Set<() => void>();
const emit = () => listeners.forEach((l) => l());

export function dismiss(id: number) {
  toasts = toasts.filter((t) => t.id !== id);
  emit();
}

/** Show a confirmation for 4 seconds. Errors are not toasted: they stay next to the control that failed. */
export function notify(text: string) {
  const id = nextId++;
  toasts = [...toasts.slice(-2), { id, text }];
  emit();
  window.setTimeout(() => dismiss(id), 4000);
}

const store = {
  subscribe(listener: () => void) {
    listeners.add(listener);
    return () => void listeners.delete(listener);
  },
  get: () => toasts,
};

export function Toaster() {
  const list = useSyncExternalStore(store.subscribe, store.get);
  return (
    <div className="toasts" role="status" aria-live="polite">
      {list.map((t) => (
        <div className="toast" key={t.id}>
          <Icon name="circle-check" />
          <span>{t.text}</span>
          <button type="button" className="icon-button sm" aria-label="Dismiss notification" onClick={() => dismiss(t.id)}>
            <Icon name="close" size={14} />
          </button>
        </div>
      ))}
    </div>
  );
}

/* ---------- a crash in one screen keeps the navigation usable ---------- */

export class ErrorBoundary extends Component<{ children: ReactNode }, { error?: Error }> {
  state: { error?: Error } = {};

  static getDerivedStateFromError(error: Error) {
    return { error };
  }

  componentDidCatch(error: Error, info: ErrorInfo) {
    console.warn("Screen failed to render", error, info.componentStack);
  }

  render() {
    if (!this.state.error) return this.props.children;
    return (
      <div className="page">
        <section className="card error-state" role="alert">
          <h1>This screen could not be shown</h1>
          <p className="muted">
            Something in the data was not what the screen expected. Your work is saved on the server; reloading usually fixes this.
          </p>
          <p className="small">
            <code>{this.state.error.message}</code>
          </p>
          <div className="row">
            <button className="button primary" type="button" onClick={() => window.location.reload()}>
              Reload the page
            </button>
            <a className="button" href="/">
              Go to the dashboard
            </a>
          </div>
        </section>
      </div>
    );
  }
}

/* ---------- connection ---------- */

export function OfflineNote() {
  const [online, setOnline] = useState(() => navigator.onLine);
  useEffect(() => {
    const on = () => setOnline(true);
    const off = () => setOnline(false);
    window.addEventListener("online", on);
    window.addEventListener("offline", off);
    return () => {
      window.removeEventListener("online", on);
      window.removeEventListener("offline", off);
    };
  }, []);
  if (online) return null;
  return (
    <p className="note warn" role="alert">
      <span className="note-head">You are offline.</span>
      Screens show what was loaded last. Changes cannot be saved until the connection returns.
    </p>
  );
}
