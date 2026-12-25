// What lab/stress/view.py answers. In a file of its own, because only one page asks.
import { ApiError } from "./client.ts";

export type Try = { seed: number; ok: boolean | null; words: string; session_id: string | null; run_id: string | null; step: number | null; at: number; seconds: number };
export type Cell = { words: string; ok: boolean | null; ran: number; good: number; steps: number | null; session_id: string | null; run_id: string | null; step: number | null; tries: Try[] };
export type Fault = { id: string; came_to: "prevented" | "hole" | "harmless" | "open"; group: string; title: string; what: string; guard: string; guard_words: string; goal: string; known: string; calm: string; on: Cell | null; off: Cell | null };
export type Job = { running: boolean; stopping: boolean; stopped: boolean; done: number; total: number; error: string | null; at_work: { fault: string; side: "on" | "off"; seed: number }[] };
export type Matrix = {
  rows: Fault[]; sentence: string; note: string; job: Job | null;
  totals: { faults: number; ran: number; prevented: number; holes: number; harmless: number; runs: number };
  last: { planned: number; done: number; ended: "done" | "stopped" | "broke" | null } | null; // the last press of the button
  tried: { at: number; version: string; same_code: boolean; now: string } | null;
};

async function call<T>(path: string, body?: unknown): Promise<T> {
  const res = await fetch(path, body === undefined ? undefined : { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify(body) }).catch(() => { throw new ApiError(0, "The lab server does not answer."); });
  const answer = await res.json().catch(() => ({ error: `The server said ${res.status}.` }));
  if (!res.ok) throw new ApiError(res.status, String(answer.error));
  return answer as T;
}
export const stress = {
  read: () => call<Matrix>("/api/stress"),
  run: (times: number, faults?: string[]) => call("/api/stress/run", { times, faults }),
  stop: () => call("/api/stress/stop", {}),
};
