import { useCallback, useEffect, useRef, useState, useSyncExternalStore } from "react";
import { activity, load, remembered } from "./api";
import { notify } from "./feedback";
import type { Persona, Twin } from "./types";

export interface Loaded<T> {
  data: T | undefined;
  error: string | undefined;
  loading: boolean;
  reload: () => void;
}

/**
 * GET a path. `pollWhile` keeps refreshing every 2 s while it returns true.
 * A null path means "not needed yet". Old data stays visible while the same path reloads, and a path
 * seen before shows its last answer at once. Pass `fresh` where that answer would seed an edit form.
 */
export function useApi<T>(path: string | null, pollWhile?: (data: T | undefined) => boolean, fresh = false): Loaded<T> {
  const [state, setState] = useState<{ path: string | null; data?: T; error?: string }>({ path });
  const [tick, setTick] = useState(0);
  const poll = useRef(pollWhile);
  poll.current = pollWhile;

  useEffect(() => {
    if (!path) return;
    let live = true;
    let timer: number | undefined;
    const run = async () => {
      let data: T | undefined;
      try {
        data = await load<T>(path);
        if (live) setState({ path, data });
      } catch (e) {
        const earlier = fresh ? undefined : remembered<T>(path);
        if (live) setState((s) => ({ path, data: s.path === path ? (s.data ?? earlier) : earlier, error: (e as Error).message }));
      }
      if (live && poll.current?.(data)) timer = window.setTimeout(run, 2000);
    };
    run();
    return () => {
      live = false;
      window.clearTimeout(timer);
    };
  }, [path, tick, fresh]);

  const answered = state.path === path && (state.data !== undefined || state.error !== undefined);
  const data = answered ? state.data : path && !fresh ? remembered<T>(path) : undefined;
  const error = answered ? state.error : undefined;
  return {
    data,
    error,
    loading: !!path && data === undefined && !error,
    reload: useCallback(() => setTick((t) => t + 1), []),
  };
}

/**
 * Run a write action, exposing busy and error state for the form that triggered it. `success` is announced as a
 * short confirmation when the action finishes; a failure stays as `error` next to the control.
 */
export function useAction() {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string>();
  const live = useRef(true);
  useEffect(() => {
    live.current = true;
    return () => {
      live.current = false;
    };
  }, []);
  const run = useCallback(async (action: () => Promise<void>, success?: string) => {
    setBusy(true);
    setError(undefined);
    try {
      await action();
      if (success) notify(success);
    } catch (e) {
      if (live.current) setError((e as Error).message);
    } finally {
      if (live.current) setBusy(false);
    }
  }, []);
  return { busy, error, run, setError };
}

/** True while any request is in progress. */
export const useBusy = () => useSyncExternalStore(activity.subscribe, activity.busy);

/** A participant id as people know it: the twin's or persona's name. Ids carry a workspace prefix. */
export function useNames() {
  const twins = useApi<Twin[]>("/api/twins");
  const personas = useApi<Persona[]>("/api/personas");
  return useCallback(
    (id: string) =>
      twins.data?.find((t) => t.id === id)?.profile.name ??
      personas.data?.find((p) => p.id === id)?.name ??
      id.replace(/^ws_[0-9a-f]+_/, ""),
    [twins.data, personas.data],
  );
}
