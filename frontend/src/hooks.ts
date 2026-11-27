import { useCallback, useEffect, useRef, useState } from "react";
import { get } from "./api";

export interface Loaded<T> {
  data: T | undefined;
  error: string | undefined;
  loading: boolean;
  reload: () => void;
}

/**
 * GET a path. `pollWhile` keeps refreshing every 2 s while it returns true.
 * A null path means "not needed yet". Old data stays visible while the same path reloads.
 */
export function useApi<T>(path: string | null, pollWhile?: (data: T | undefined) => boolean): Loaded<T> {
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
        data = await get<T>(path);
        if (live) setState({ path, data });
      } catch (e) {
        if (live) setState((s) => ({ path, data: s.path === path ? s.data : undefined, error: (e as Error).message }));
      }
      if (live && poll.current?.(data)) timer = window.setTimeout(run, 2000);
    };
    run();
    return () => {
      live = false;
      window.clearTimeout(timer);
    };
  }, [path, tick]);

  const current = state.path === path ? state : { path };
  return {
    data: (current as { data?: T }).data,
    error: (current as { error?: string }).error,
    loading: !!path && !("data" in current && current.data !== undefined) && !("error" in current && current.error),
    reload: useCallback(() => setTick((t) => t + 1), []),
  };
}

/** Run a write action, exposing busy and error state for the form that triggered it. */
export function useAction() {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string>();
  const run = useCallback(async (action: () => Promise<void>) => {
    setBusy(true);
    setError(undefined);
    try {
      await action();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }, []);
  return { busy, error, run, setError };
}
