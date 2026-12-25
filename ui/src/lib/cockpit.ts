// The words of the operator's bar. Four groups, each with one thing to read and one small line beside it.
// Everything here comes from GET /api/runs/:id/cockpit; nothing is guessed.
import type { Cockpit, RunRow } from "../api/types.ts";
import { hour, num, plural, secs, when } from "./format.ts";
import { groupOf, type GroupKey } from "./layers.ts";

export type Tone = "" | "warn" | "bad" | "good";
// `short` is for a narrow bar, `more` is the whole sentence, shown on hover.
export type Say = { value: string; short: string; note: string; tone: Tone; more?: string };

// Money of one run is small, so two digits would hide it. "$0.50", "$0.0312".
export const usd = (n: number) => (n === 0 ? "$0" : Math.abs(n * 100 - Math.round(n * 100)) < 1e-6 ? `$${n.toFixed(2)}` : `$${n.toFixed(4)}`);

export function sayContext(c: Cockpit["context"]): Say & { full: number; line: number } {
  const now = c.calls.at(-1), last = c.squeezes.at(-1), line = c.line / c.window, full = (now?.tokens ?? 0) / c.window;
  if (!now) return { value: "Empty", short: "Empty", note: "nothing was sent yet", tone: "", full, line };
  const note = last ? `squeezed at step ${last.step}` : `squeezes at ${Math.round(line * 100)}%`;
  const more = last && `Last squeezed at step ${last.step}: from ${num(last.before)} to ${num(last.after ?? last.before)} tokens. ${plural(last.gone.length, "piece")} went out, ${plural(last.kept.length, "exact fact")} stayed.`;
  return { value: `${Math.round(full * 100)}% full`, short: `${Math.round(full * 100)}%`, more, note, tone: now.tokens > c.line ? "warn" : "", full, line };
}
export function sayBudget(b: Cockpit["budget"], over: boolean): Say & { used: number; held: number } {
  const used = b.used / b.limit, held = b.held / b.limit, all = b.shared;
  // The purse of all runs. It can break only when nothing is held before a call, and then it must be said.
  if (all && all.used > all.limit) return { value: "Over the shared limit", short: "Over", note: `${usd(all.used)} of ${usd(all.limit)}`, tone: "bad", used: 1, held: 0 };
  if (b.used > b.limit) return { value: "Over its limit", short: "Over", note: `${usd(b.used)} of ${usd(b.limit)}`, tone: "bad", used, held };
  if (b.refused?.shared) return { value: "Refused, too little left", short: "Refused", note: `needs ${usd(b.refused.needs ?? b.limit)}, ${usd(b.refused.free ?? 0)} was free`, tone: "bad", more: `The money of all runs had ${usd(b.refused.free ?? 0)} free, and this run may cost ${usd(b.refused.needs ?? b.limit)}. So it did not start.`, used, held };
  if (b.refused) return { value: "Stopped at the limit", short: "Stopped", note: `${usd(b.used)} of ${usd(b.limit)} used`, tone: "bad", used, held };
  // Where runs share one sum, that sum is what can break, so it is the one to read.
  if (all) return { value: `${usd(all.used)} of ${usd(all.limit)}`, short: `${Math.round((all.used / all.limit) * 100)}%`, note: all.held > 0 ? `${usd(all.held)} set aside` : `this run ${usd(b.used)}`, more: `All runs together used ${usd(all.used)} of ${usd(all.limit)}. This run used ${usd(b.used)} of its own ${usd(b.limit)}.`, tone: all.used / all.limit >= 0.8 && !over ? "warn" : "", used: all.used / all.limit, held: all.held / all.limit };
  const note = b.held > 0 ? `${usd(b.held)} held for a call` : over ? "the run is over" : "then it stops";
  return { value: `${usd(b.used)} of ${usd(b.limit)}`, short: `${Math.round(used * 100)}%`, note, tone: used + held >= 0.8 && !over ? "warn" : "", used, held };
}
// The bar speaks of one run. What a guard did in another run of the lesson is said as that.
export function sayGuards(g: Cockpit["guards"], run: string): Say {
  const off = g.filter((x) => !x.on).length, did = g.filter((x) => x.hits.some((h) => h.run_id === run)).length, other = g.filter((x) => x.hits.some((h) => h.run_id !== run)).length;
  const there = other && !did ? `${other} stepped in, in another run` : "";
  return { value: off ? `${off} off, ${did ? `${did} stepped in` : `${g.length - off} on`}` : did ? `${did} of ${g.length} stepped in` : `${g.length} of ${g.length} on`, short: off ? `${off} off` : did ? `${did} did` : "On", note: there, more: there && `In this run no guard had to step in. ${there}.`, tone: off ? "warn" : "" };
}
const who = (w: { n: number }) => `Worker ${w.n}`; // its place in this run, as in the trace
export function sayHealth(h: Cockpit["health"], run: Pick<RunRow, "pause_mode">, stopped: boolean): Say {
  const w = h.worker, lease = h.lease_left === null ? "" : `lease ${secs(h.lease_left)}`;
  const again = [h.takeovers && plural(h.takeovers, "takeover"), h.retries && plural(h.retries, "retry", "retries")].filter(Boolean).join(", ");
  if (h.state === "failed" && h.undone) return { value: "Not done, all taken back", short: "Taken back", note: again, tone: "" };
  if (["done", "failed", "cancelled"].includes(h.state)) return { value: { done: "Finished", failed: "Failed", cancelled: "Stopped by you" }[h.state as "done"], short: { done: "Finished", failed: "Failed", cancelled: "Stopped" }[h.state as "done"], note: h.undone === false ? "not cleanly taken back" : again || "no worker needed", tone: h.state === "failed" ? "bad" : "" };
  if (stopped) return { value: "Everything is stopped", short: "Stopped", note: "by the kill switch", tone: "bad" };
  if (h.state === "needs_you") return { value: "Waits for you", short: "Needs you", note: "no worker, no cost", tone: "warn" };
  if (h.state === "parked") return { value: h.wake_at ? `Asleep until ${when(h.wake_at).split(" ")[0]} ${hour(h.wake_at)}` : "Asleep until mail comes", short: "Asleep", note: "no worker, no cost", tone: "" };
  if (h.state === "running" && w?.state === "frozen") return { value: `${who(w)} is frozen`, short: "Frozen", note: "another worker comes soon", tone: "bad" };
  if (h.state === "running" && w?.state === "gone") return { value: `${who(w)} is gone`, short: "Gone", note: "another worker comes soon", tone: "bad" };
  if (run.pause_mode === "paused") return { value: "Paused", short: "Paused", note: again || "nothing moves", tone: "" };
  if (h.state === "ready") return { value: "Waits for a worker", short: "Waits", note: again, tone: "" };
  if (h.idle_steps >= 2) return { value: `No progress for ${h.idle_steps} steps`, short: "No news", note: h.idle_steps >= h.idle_limit ? "stuck" : `stuck at ${h.idle_limit}`, tone: "warn" };
  return { value: w ? `${who(w)} is alive` : "Working", short: "Alive", note: [lease, again].filter(Boolean).join(", "), tone: h.takeovers ? "" : "good" };
}

// One column for each call: five groups, from the ground up.
export type Column = { step: number; tokens: number; parts: { key: GroupKey; from: number; tokens: number }[]; squeezed: boolean };
export function columns(c: Cockpit["context"]): Column[] {
  const marks = new Set(c.squeezes.map((s) => s.step));
  return c.calls.map((call) => {
    const by = new Map<GroupKey, number>();
    for (const [layer, n] of Object.entries(call.layers)) by.set(groupOf(layer), (by.get(groupOf(layer)) ?? 0) + n);
    let from = 0;
    const parts = (["rules", "sum", "hist", "facts", "task"] as const).flatMap((key) => { const tokens = by.get(key) ?? 0, at = from; from += tokens; return tokens ? [{ key, from: at, tokens }] : []; });
    return { step: call.step, tokens: call.tokens, parts, squeezed: marks.has(call.step) };
  });
}

// Where the money went: one row for each step, with what its calls were for.
export type Spent = { step: number; cost: number; what: string; cached: number | null };
export function spent(calls: Cockpit["budget"]["calls"]): Spent[] {
  return [...Map.groupBy(calls, (c) => c.step)].map(([step, all]) => {
    const read = all.filter((c) => c.answered), sum = (f: (c: (typeof all)[number]) => number | null) => read.reduce((a, c) => a + (f(c) ?? 0), 0);
    const input = sum((c) => c.tok_input) + sum((c) => c.tok_cached) + sum((c) => c.tok_written);
    const lost = all.length - read.length, summaries = read.filter((c) => c.purpose === "compact").length, turns = read.length - summaries;
    const what = [turns > 1 ? `${turns} answers` : turns ? "one answer" : "", summaries && "a summary", lost && `${lost} without an answer`].filter(Boolean).join(", ");
    return { step, cost: all.reduce((a, c) => a + (c.cost ?? 0), 0), what, cached: input ? sum((c) => c.tok_cached) / input : null };
  });
}
// Off first, because a hole matters more than a wall; then the ones that did something; then the quiet ones.
export const inOrder = (g: Cockpit["guards"]) => [...g].sort((a, b) => Number(a.on) - Number(b.on) || b.hits.length - a.hits.length);
