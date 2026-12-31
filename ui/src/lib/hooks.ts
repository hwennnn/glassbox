import { createContext, useContext, useCallback, useEffect, useRef, useState, useSyncExternalStore } from "react";
import { blobText } from "../api/client.ts";

export type Loaded<T> = { data: T | null; error: string | null; loading: boolean; reload: () => void };
// Keeps the old answer on screen while a new one is read, so nothing flickers during play.
// `scope` names the thing itself; when that changes the old answer must not stay.
export function useLoad<T>(scope: string | null, version: unknown, load: () => Promise<T>): Loaded<T> {
  const [state, set] = useState<{ scope: string | null; data: T | null; error: string | null }>({ scope: null, data: null, error: null });
  const [nonce, setNonce] = useState(0);
  const fn = useRef(load);
  fn.current = load;
  useEffect(() => {
    if (scope === null) return;
    let live = true;
    fn.current().then(
      (data) => live && set({ scope, data, error: null }),
      (err: Error) => live && set((old) => ({ scope, data: old.scope === scope ? old.data : null, error: err.message })),
    );
    return () => { live = false; };
  }, [scope, version, nonce]);
  const reload = useCallback(() => setNonce((n) => n + 1), []);
  const mine = state.scope === scope && scope !== null;
  return { data: mine ? state.data : null, error: mine ? state.error : null, loading: scope !== null && !mine, reload };
}
export const TextSource = createContext(blobText);
export function useBlob(sha: string | null) {
  const readText = useContext(TextSource);
  return useLoad(sha, 0, () => readText(sha!));
}

// The address bar holds what is open, so reload and Back work.
export type Route = { lesson?: string; variant?: string; mode?: string; pane?: string; at?: string; s?: string; view?: string; run?: string; step?: string; part?: string; left?: string; sheet?: string; cmp?: string; v?: string; doc?: string; page?: string; q?: string; x?: string; sql?: string };
const read = () => location.hash;
const listen = (fn: () => void) => { addEventListener("hashchange", fn); return () => removeEventListener("hashchange", fn); };
export function useRoute(): [Route, (patch: Route, replace?: boolean) => void] {
  const hash = useSyncExternalStore(listen, read);
  const route = Object.fromEntries(new URLSearchParams(hash.slice(1))) as Route;
  const go = useCallback((patch: Route, replace = false) => {
    const next = new URLSearchParams(location.hash.slice(1));
    for (const [k, v] of Object.entries(patch)) if (v === undefined || v === "") next.delete(k); else next.set(k, v);
    if (replace) { history.replaceState(null, "", "#" + next); dispatchEvent(new HashChangeEvent("hashchange")); } else location.hash = next.toString();
  }, []);
  return [route, go];
}

export function useMedia(query: string): boolean {
  return useSyncExternalStore((fn) => { const m = matchMedia(query); m.addEventListener("change", fn); return () => m.removeEventListener("change", fn); }, () => matchMedia(query).matches);
}
// A pane that can be dragged. The width is kept for the next visit.
export function useWidth(key: string, first: number, min: number, max: number): [number, (v: number) => void] {
  const [v, set] = useStored(`width:${key}`, String(first));
  return [Math.min(max, Math.max(min, Number(v) || first)), (next) => set(String(Math.round(Math.min(max, Math.max(min, next)))))];
}
export function useStored(key: string | null, first: string): [string, (v: string) => void] {
  const [v, set] = useState(() => key ? localStorage.getItem(key) ?? first : first);
  return [v, (next) => { if (key) localStorage.setItem(key, next); set(next); }];
}
