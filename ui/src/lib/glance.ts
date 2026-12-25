// The run in one glance: how it stands, and the places where something cut in or put it right.
// Taken from the rows of the trace and from the shop's own books, never from the agent's words.
import type { RunDetail, World } from "../api/types.ts";
import { books, damageIn } from "./facts.ts";
import { cost, plural } from "./format.ts";
import type { Part } from "./story.ts";
import { spansIn, type Item } from "./trace.ts";

export type Mark = { key: string; look: "bad" | "ok" | "warn" | "sleep" | "ask" | ""; text: string; small: string; to: { step: number; part: Part } | null; steps: number }; // steps: the quiet ones before it
export type Glance = { tone: "good" | "bad" | "warn" | ""; head: string; marks: Mark[]; more: number; after: number };

// The purse that all runs of a lesson share. Nobody writes an event when it is broken: that is the mistake.
export type Purse = { limit: number; used: number; runs: number };
export const isBroken = (p: Purse | null) => !!p && p.used > p.limit;
export const brokenSay = (p: Purse) => `The limit is broken: ${p.runs > 1 ? "the runs spent" : "it spent"} ${cost(p.used)}${p.runs > 1 ? " together" : ""}, and ${cost(p.limit)} was allowed.`;

const WEIGHT: Record<Mark["look"], number> = { bad: 5, ok: 4, ask: 3, warn: 2, "": 1, sleep: 1 };
const ENDS = /^(Finished|Not done, all taken back|The job was not done|Gave up|Out of money|You stopped it|This shift is over|Asleep now)/;
export function glanceOf(r: RunDetail, items: Item[], world: World | null, most = 7, purse: Purse | null = null, stopped = false): Glance {
  const all: (Mark & { at: number; own: number })[] = [], quiet = new Set<number>();
  let count = 0;
  const put = (m: Omit<Mark, "steps">, own = 0) => all.push({ ...m, steps: 0, at: count - own, own }); // own: the mark is a step itself
  for (const i of items) {
    if (i.type === "event") { if (!ENDS.test(i.text)) put({ key: i.key, look: i.look, text: i.text, small: i.small, to: i.to }); continue; }
    for (const s of spansIn([i])) {
      if (!quiet.has(s.step.step)) { quiet.add(s.step.step); count++; }
      const ask = s.did.kind === "ask", no = /^Was stopped/.test(s.text);
      if (s.last && (ask || no)) put({ key: s.key, look: ask ? "ask" : "warn", text: s.text, small: s.small, to: { step: s.step.step, part: ask ? "chose" : "happened" } }, 1);
    }
  }
  // Too many for one line: what matters least goes, and the line says how many are gone.
  let marks = all;
  for (let w = 1; w <= 5 && marks.length > most; w++) { const spare = marks.filter((m) => WEIGHT[m.look] === w).slice(-(marks.length - most)); marks = marks.filter((m) => !spare.includes(m)); }
  let last = 0;
  const line = marks.map(({ at, own, ...m }) => { const steps = Math.max(0, at - last); last = at + own; return { ...m, steps }; });
  return { ...headOf(r, items, world, purse, stopped), marks: line, more: all.length - marks.length, after: count - last };
}
function headOf(r: RunDetail, items: Item[], world: World | null, purse: Purse | null, stopped: boolean): Pick<Glance, "tone" | "head"> {
  const mine = <T extends { run_id: string | null }>(rows: T[]) => rows.filter((x) => x.run_id === r.run.id);
  const bot = /^pip/.test(r.run.agent); // the answers of a bot are in the chat, and count as texts in the books
  // A copy shares its past with the run it came from, and the rows of that past carry the other name.
  const has = world && !r.run.parent_run_id ? books({ ...world, bank: mine(world.bank), mail: mine(world.mail), texts: bot ? [] : mine(world.texts) }) : "", made = has ? `It made ${has}.` : "";
  const end = items.findLast((i) => i.type === "event" && ENDS.test(i.text)), text = end?.type === "event" ? end.text : "", why = end?.type === "event" ? end.small : "";
  const say = (...s: string[]) => s.filter(Boolean).join(" ");
  if (isBroken(purse)) return { tone: "bad", head: say(brokenSay(purse!), `${r.run.state === "done" ? `${text || "Finished"}` : "This run goes on"} all the same.`, made) };
  // The checks can hold and the world can still be wrong, so the world is asked first. A green tick needs both.
  const harm = damageIn(world, r.run.id), lost = r.run.state === "done" && world && !r.run.parent_run_id ? items.flatMap((i) => (i.type === "event" ? (/^The (mail|text|bank) service said OK/.exec(i.text)?.[1] ?? []) : [])).find((k) => !mine(k === "mail" ? world.mail : k === "text" ? world.texts : world.bank).length) : undefined;
  const over = r.run.state === "done" ? "The run finished all the same." : r.run.state === "needs_you" ? (r.approvals.some((a) => a.state === "open") ? "It waits for your answer." : "It stopped, and needs a person.") : "";
  if (harm.length) return { tone: "bad", head: say(harm.map((h) => `${h.text}.`).join(" "), over, made) };
  if (lost) return { tone: "bad", head: say(`It says that it is done, and the ${lost === "bank" ? "bank has no payment" : lost === "mail" ? "outbox has no mail" : "text service sent no text"}.`, why === "nobody checked" ? "Nobody checked." : "") };
  // The same order and the same words as Health in the bar.
  if (stopped && !/^(done|failed|cancelled)$/.test(r.run.state)) return { tone: "bad", head: say("Everything is stopped, by the kill switch.", made) };
  if (r.run.state === "running" && r.worker?.state === "frozen") return { tone: "bad", head: say("Its worker is frozen. Nobody works on it until the lease runs out.", made) };
  if (r.run.state === "running" && r.worker?.state === "gone") return { tone: "warn", head: say("Its worker is gone. A new one takes over when the lease runs out.", made) };
  if (r.run.state === "running" && r.run.pause_mode === "paused") return { tone: "", head: say("Paused. Nothing moves.", made) };
  switch (r.run.state) {
    case "done": return { tone: end?.type === "event" && (end.look === "warn" || end.look === "bad") ? "warn" : why === "nobody checked" ? "" : "good", head: say(`${text || "Finished"}.`, made, why && `${why.charAt(0).toUpperCase()}${why.slice(1)}.`) };
    case "failed": if (r.run.outcome === "taken_back") return { tone: "", head: say(`Not done, all taken back${why ? `: ${why}` : ""}.`, made) }; return { tone: "bad", head: say(`${text || "It gave up"}${why ? `: ${why}` : ""}.`, made) };
    case "cancelled": return { tone: "", head: say("You stopped it.", made) };
    case "needs_you": return { tone: "warn", head: say(r.approvals.some((a) => a.state === "open") ? "It waits for your answer." : "It stopped, and needs a person.", made) };
    case "parked": return { tone: "", head: say(bot ? "It rests. Write to it, and it wakes up." : "Asleep. Nothing runs, and nothing is paid for.", made) };
    default: return { tone: "", head: say(r.steps.length ? `At work, ${plural(r.steps.length, "step")} so far.` : "Not started yet.", made) };
  }
}
