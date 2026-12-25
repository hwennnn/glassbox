// Every step of the open run, in full: the lane of context sizes and "in 9 of 14 calls" need them all.
// A finished step never changes, so it is read once. The step under way is read again when it has news.
import { useEffect, useRef, useState } from "react";
import { api } from "../api/client.ts";
import type { RunDetail, StepDetail } from "../api/types.ts";

export type Details = Map<number, StepDetail>;
const NONE: Details = new Map();
const kept = new Map<string, { seq: number; d: StepDetail }>(); // by run and step, for as long as the page is open
export function useDetails(run: RunDetail | null): Details {
  const [, again] = useState(0);
  const busy = useRef(false);
  const id = run?.run.id, last = run?.steps.at(-1)?.last_seq;
  const map = useRef({ id: "", stamp: "", map: NONE });
  useEffect(() => {
    if (!run || busy.current) return;
    let live = true;
    void (async () => {
      busy.current = true;
      const todo = run.steps.filter((s) => kept.get(`${run.run.id}/${s.step}`)?.seq !== s.last_seq);
      // A few at a time, so that a run of thirty steps does not hold up the live events.
      for (let i = 0; i < todo.length && live; i += 5) {
        await Promise.all(todo.slice(i, i + 5).map((s) => api.step(run.run.id, s.step).then((d) => kept.set(`${run.run.id}/${s.step}`, { seq: s.last_seq, d }), () => {})));
        if (live) again((n) => n + 1);
      }
      busy.current = false;
      if (!live || todo.length) again((n) => n + 1);
    })();
    return () => { live = false; };
  }, [id, last, busy.current]);
  if (!run) return NONE;
  // The same map as long as nothing changed, so that what is computed from it is not computed again.
  const have = run.steps.map((s) => kept.get(`${run.run.id}/${s.step}`)?.seq ?? 0), stamp = have.join();
  if (map.current.id !== id || map.current.stamp !== stamp) map.current = { id: id!, stamp, map: new Map(run.steps.flatMap((s) => { const k = kept.get(`${run.run.id}/${s.step}`); return k ? [[s.step, k.d] as const] : []; })) };
  return map.current.map;
}

// The steps of every run of the session, by run and step: some lessons are about many runs at once.
export function useAllDetails(runs: RunDetail[]): Map<string, StepDetail> {
  const [, again] = useState(0);
  const all = runs.flatMap((r) => r.steps.map((s) => ({ run: r.run.id, key: `${r.run.id}/${s.step}`, s }))), stamp = all.map((x) => x.key + x.s.last_seq).join();
  useEffect(() => {
    let live = true;
    void (async () => {
      const todo = all.filter((x) => kept.get(x.key)?.seq !== x.s.last_seq);
      for (let i = 0; i < todo.length && live; i += 6) {
        await Promise.all(todo.slice(i, i + 6).map((x) => api.step(x.run, x.s.step).then((d) => kept.set(x.key, { seq: x.s.last_seq, d }), () => {})));
        if (live) again((n) => n + 1);
      }
    })();
    return () => { live = false; };
  }, [stamp]);
  return new Map(all.flatMap((x) => { const k = kept.get(x.key); return k ? [[x.key, k.d] as const] : []; }));
}

// The life of one block: in which calls it stood, and what it cost in all of them.
export type Life = { since: number; calls: number; of: number; cost: number };
export function lifeOf(all: Details, layer: string, title: string, step: number): Life {
  const calls = [...all.values()].filter((d) => d.context && d.call).sort((a, b) => a.step - b.step);
  let n = 0, cost = 0, since = step;
  for (const d of calls) { const b = d.context!.blocks.find((x) => x.layer === layer && x.title === title); if (b) { n++; cost += priceOf(b.tokens, b.cache); } }
  for (const d of calls.filter((x) => x.step <= step).reverse()) { if (!d.context!.blocks.some((x) => x.layer === layer && x.title === title)) break; since = d.step; }
  return { since, calls: n, of: calls.length, cost };
}
// A group is as old as the oldest block that stands in it now.
export const sinceOf = (all: Details, blocks: { layer: string; title: string }[], step: number): number => Math.min(step, ...blocks.map((b) => lifeOf(all, b.layer, b.title, step).since));
// Made-up prices, the same as in lab/config.py: dollars for a million tokens.
const PRICE = { read: 0.3, write: 3.75, none: 3 };
export const priceOf = (tokens: number, cache: "read" | "write" | "none") => (tokens * PRICE[cache]) / 1e6;
