// The only place that talks to the backend.

export const API_BASE = (import.meta.env.VITE_API_URL ?? "").replace(/\/+$/, "");

type Key = "session" | "workspace";

/** Per-browser state. Storage can be unavailable (private windows), so failures fall back to memory. */
const memory: Partial<Record<Key, string>> = {};
export const stored = {
  get(key: Key): string {
    try {
      return localStorage.getItem(`pp.${key}`) ?? memory[key] ?? "";
    } catch {
      return memory[key] ?? "";
    }
  },
  set(key: Key, value: string) {
    memory[key] = value;
    try {
      if (value) localStorage.setItem(`pp.${key}`, value);
      else localStorage.removeItem(`pp.${key}`);
    } catch {
      /* kept in memory for this tab */
    }
  },
};

let onSignedOut: () => void = () => {};
export const whenSignedOut = (handler: () => void) => {
  onSignedOut = handler;
};

/** The last good answer per path, shown at once while a fresh one is fetched. Any write empties it. */
const answers = new Map<string, unknown>();
const pending = new Map<string, Promise<unknown>>();
let generation = 0;
export function forget() {
  generation += 1;
  answers.clear();
  pending.clear();
}
export const remembered = <T>(path: string) => answers.get(path) as T | undefined;

/** Requests in progress, for the loading bar. */
let active = 0;
const watchers = new Set<() => void>();
const count = (by: number) => {
  active += by;
  watchers.forEach((w) => w());
};
export const activity = {
  subscribe(watcher: () => void) {
    watchers.add(watcher);
    return () => void watchers.delete(watcher);
  },
  busy: () => active > 0,
};

export class ApiError extends Error {
  status: number;
  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

function describe(status: number, body: unknown): string {
  const detail = (body as { detail?: unknown } | null)?.detail;
  if (Array.isArray(detail)) {
    return detail
      .map((d: { loc?: unknown[]; msg?: string }) => `${(d.loc ?? []).slice(1).join(" ")}: ${d.msg ?? "invalid"}`)
      .join("; ");
  }
  if (typeof detail === "string") return detail;
  if (status === 401) return "Your session has ended. Sign in again.";
  if (status === 403) return "You do not have permission to do this. Ask a workspace owner for a different role.";
  if (status === 404) return "This item was not found. It may have been removed, or it belongs to another workspace.";
  if (status === 429) return "Too many requests at once. Wait a few seconds and try again.";
  if (status >= 500) return `The server had a problem (HTTP ${status}). Try again in a moment; if it keeps happening, check the server log.`;
  return `The request failed (HTTP ${status}).`;
}

/** A free-plan server can take about a minute to wake up; after this the request is given up. */
const TIMEOUT_MS = 90_000;

async function send(path: string, init: RequestInit = {}): Promise<Response> {
  const headers = new Headers(init.headers);
  const token = stored.get("session");
  if (token) headers.set("Authorization", `Bearer ${token}`);
  const workspace = stored.get("workspace");
  if (workspace) headers.set("X-Workspace", workspace);
  let response: Response;
  count(1);
  try {
    response = await fetch(API_BASE + path, { ...init, headers, signal: AbortSignal.timeout(TIMEOUT_MS) });
  } catch (e) {
    if ((e as Error).name === "TimeoutError") {
      throw new ApiError(0, "The server took too long to answer. It may be starting up: try again in a minute.");
    }
    throw new ApiError(0, navigator.onLine
      ? "Cannot reach the server. Check that it is running; a sleeping free-plan server takes about a minute to wake."
      : "You are offline. Reconnect and try again.");
  } finally {
    count(-1);
  }
  if (!response.ok) {
    const body = await response.json().catch(() => null);
    if (response.status === 401 && token && !path.startsWith("/api/auth/login")) {
      stored.set("session", "");
      forget();
      onSignedOut();
    }
    throw new ApiError(response.status, describe(response.status, body));
  }
  return response;
}

export async function get<T>(path: string): Promise<T> {
  const response = await send(path);
  try {
    return (await response.json()) as T;
  } catch {
    throw new ApiError(response.status, "The backend sent an unexpected reply. Check VITE_API_URL.");
  }
}

/** `get` for screens: identical requests already in flight are shared, and the answer is remembered. */
export function load<T>(path: string): Promise<T> {
  let request = pending.get(path) as Promise<T> | undefined;
  if (!request) {
    const started = generation;
    const mine: Promise<T> = get<T>(path)
      .then((data) => {
        if (started === generation) answers.set(path, data);
        return data;
      })
      .finally(() => {
        if (pending.get(path) === mine) pending.delete(path);
      });
    pending.set(path, mine);
    request = mine;
  }
  return request;
}

async function write<T>(method: "POST" | "PATCH" | "PUT" | "DELETE", path: string, body?: unknown): Promise<T> {
  forget();
  const response = await send(path, {
    method,
    body: body === undefined ? undefined : JSON.stringify(body),
    headers: body === undefined ? {} : { "Content-Type": "application/json" },
  }).finally(forget); // reads that started during the write may be out of date
  return response.status === 204 ? (undefined as T) : ((await response.json()) as T);
}

export const post = <T>(path: string, body?: unknown) => write<T>("POST", path, body ?? {});
export const patch = <T>(path: string, body: unknown) => write<T>("PATCH", path, body);
export const put = <T>(path: string, body: unknown) => write<T>("PUT", path, body);
export const remove = (path: string, body?: unknown) => write<void>("DELETE", path, body);

export const getText = async (path: string) => (await send(path)).text();

export async function download(path: string, filename: string) {
  const blob = await (await send(path)).blob();
  const link = document.createElement("a");
  link.href = URL.createObjectURL(blob);
  link.download = filename;
  link.click();
  setTimeout(() => URL.revokeObjectURL(link.href), 1000);
}

/** Screenshot URLs from the API are signed and relative to the backend. */
export const asset = (url: string) => API_BASE + url;
