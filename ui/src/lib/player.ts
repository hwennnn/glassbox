import { api } from "../api/client.ts";
import type { SessionRow } from "../api/types.ts";
import { isOver } from "./derive.ts";
import { wayOf } from "./guides.ts";

// Plays lessons by itself, so that there are steps to look at. It does what the guide tells a person to do:
// press Play, answer the question, wake the worker that was frozen. Each one is an ordinary run of the lesson.
export const TOUR: [lesson: number, variant: number][] = [[1, 0], [2, 1], [2, 0], [3, 1], [3, 0], [4, 2], [4, 0], [5, 1], [5, 0], [6, 1], [6, 0]];
export type Playing = { at: number; of: number; now: string; state: "off" | "on" | "done" | "stopped" | "failed"; error: string; first: string };
let state: Playing = { at: 0, of: TOUR.length, now: "", state: "off", error: "", first: "" };
const all = new Set<() => void>();
const set = (patch: Partial<Playing>) => { state = { ...state, ...patch }; all.forEach((fn) => fn()); };
// It lives beside the pages, not in one of them: somebody may look around while it plays.
export const player = { subscribe: (fn: () => void) => { all.add(fn); return () => { all.delete(fn); }; }, get: () => state };
const wait = (ms: number) => new Promise((ok) => setTimeout(ok, ms));

export async function playTour(names: (lesson: number, variant: number) => string, tour = TOUR): Promise<void> {
  if (state.state === "on") return;
  set({ at: 0, of: tour.length, state: "on", error: "", now: "", first: "" });
  try {
    // All lessons share one clock. A lesson that is running already would be moved along with these.
    const others = (await api.sessions()).filter((s: SessionRow) => s.moving > 0);
    if (others.length) throw new Error("Another lesson is running. Pause it first, or wait until it is done.");
    for (const [i, [n, v]] of tour.entries()) {
      if (player.get().state !== "on") return;
      set({ at: i + 1, now: `Lesson ${n}, ${wayOf(n, v, names(n, v)).toLowerCase()}` });
      await playOne(n, v);
    }
    if (player.get().state === "on") set({ state: "done", now: "" });
  } catch (err) { set({ state: "failed", error: (err as Error).message }); }
}
export const stopTour = () => set({ state: "stopped", now: "" });

async function playOne(lesson: number, variant: number): Promise<void> {
  const made = await api.start(String(lesson), variant), answered = new Set<string>();
  if (!state.first) set({ first: made.session_id });
  for (const id of made.run_ids) await api.control(id, "play");
  let woken = false;
  for (const from = Date.now(); Date.now() - from < 90_000; await wait(300)) {
    const s = await api.session(made.session_id);
    if (player.get().state !== "on") { for (const r of s.runs) if (!isOver(r)) await api.control(r.id, "cancel"); return; }
    for (const r of s.runs) if (r.state === "needs_you") for (const a of (await api.run(r.id)).approvals) {
      if (a.state !== "open" || answered.has(a.id)) continue;
      answered.add(a.id);
      // "Did it arrive?" has a true answer, and the shop knows it. In lesson 5 the guide says no: the limit is reached.
      const there = a.kind === "outcome" && (await api.world(s.id)).texts.some((t) => t.op_id === a.op_id);
      if (a.kind === "question") await api.decide(a.id, "answer", a.args_hash, "accept, it is only a lesson");
      else await api.decide(a.id, a.kind === "outcome" ? (there ? "landed" : "not_landed") : lesson === 5 ? "deny" : "approve", a.args_hash);
    }
    if (!s.runs.every(isOver)) continue;
    const frozen = woken ? undefined : s.workers.find((w) => w.state === "frozen");
    if (!frozen) return;
    woken = true;
    await api.control(frozen.run_id, "thaw_worker");
    await wait(1500); // it needs a moment to try, and to be refused
  }
  throw new Error(`Lesson ${lesson} did not come to an end.`);
}
