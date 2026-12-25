// Pure functions from the event log to what is drawn. No fetching and no React here, so they are easy to test.
import type { LabEvent, RunRow, StepDetail, StepSummary, World, WorldRow } from "../api/types.ts";

export type MarkKind = "crash" | "frozen" | "takeover" | "sleep" | "wake" | "wait" | "approval" | "compaction" | "clock" | "message" | "fault" | "unknown" | "settled" | "refused" | "stop" | "end" | "other";
export const MARKS: Record<MarkKind, { word: string; sign: string; tone: "bad" | "warn" | "plain" }> = {
  crash: { word: "Killed", sign: "✕", tone: "bad" },
  frozen: { word: "Frozen", sign: "‖", tone: "bad" },
  takeover: { word: "Take-over", sign: "⇄", tone: "plain" },
  sleep: { word: "Asleep", sign: "◌", tone: "plain" },
  wake: { word: "Woke", sign: "●", tone: "plain" },
  wait: { word: "Waiting", sign: "◌", tone: "warn" },
  approval: { word: "Approval", sign: "?", tone: "warn" },
  compaction: { word: "Compaction", sign: "≡", tone: "plain" },
  clock: { word: "Clock", sign: "→", tone: "plain" },
  message: { word: "Message", sign: "“", tone: "plain" },
  fault: { word: "Fault", sign: "!", tone: "warn" },
  unknown: { word: "Unknown", sign: "?", tone: "warn" },
  settled: { word: "Settled", sign: "✓", tone: "plain" },
  refused: { word: "Refused", sign: "✕", tone: "bad" },
  stop: { word: "Stopped", sign: "■", tone: "bad" },
  end: { word: "End", sign: "■", tone: "plain" },
  other: { word: "Event", sign: "·", tone: "plain" },
};
// The server's event types are many; the screen needs a few kinds. First match wins.
const KINDS: [RegExp, MarkKind][] = [
  [/stop_all/, "stop"],
  [/killed|crash|worker[._](died|lost|dead)/, "crash"],
  [/frozen|freeze|froze/, "frozen"],
  [/lease[._](taken|claimed_over|takeover)|take_?over|worker[._]started/, "takeover"],
  [/reconcil/, "settled"],
  [/unknown/, "unknown"],
  [/refused|fenced|denied|rejected|stale/, "refused"],
  [/needs_you|waiting/, "wait"],
  [/parked|asleep|sleep/, "sleep"],
  [/woke|wake/, "wake"],
  [/approval/, "approval"],
  [/compact/, "compaction"],
  [/clock/, "clock"],
  [/^message|chat/, "message"],
  [/fault/, "fault"],
  [/run[._](done|failed|cancelled|finished)/, "end"],
];
export const kindOf = (type: string): MarkKind => KINDS.find(([re]) => re.test(type))?.[1] ?? "other";
export const isPhase = (type: string) => /^(step|phase)[._]/.test(type);

export type Item =
  | { kind: "step"; key: string; seq: number; run_id: string; step: StepSummary }
  | { kind: "mark"; key: string; seq: number; event: LabEvent; mark: MarkKind }
  | { kind: "gap"; key: string; seq: number; seconds: number; why: string; run_id: string | null }
  | { kind: "event"; key: string; seq: number; event: LabEvent };

export const GAP = 600; // ten simulated minutes with nothing happening is drawn as a gap

export type Filter = "all" | "trouble" | "waits" | "compaction" | "world" | "raw";
export function buildItems(events: LabEvent[], steps: Record<string, StepSummary[]>, run: string | null, filter: Filter, search: string): Item[] {
  const q = search.trim().toLowerCase();
  const mine = run ? events.filter((e) => e.run_id === run || e.run_id === null) : events;
  if (filter === "raw") {
    return mine.filter((e) => !q || `${e.seq} ${e.type} ${e.actor} ${e.summary} ${e.run_id} step ${e.step}`.toLowerCase().includes(q)).map((event) => ({ kind: "event", key: `e${event.seq}`, seq: event.seq, event }));
  }
  const items: Item[] = [];
  for (const [run_id, list] of Object.entries(steps)) {
    if (run && run_id !== run) continue;
    for (const step of list) items.push({ kind: "step", key: `${run_id}/${step.step}`, seq: step.first_seq, run_id, step });
  }
  const last = new Map<string, LabEvent>();
  for (const e of mine) {
    const who = e.run_id ?? "";
    const before = last.get(who);
    if (before && e.run_id && e.at_sim - before.at_sim >= GAP) {
      const kind = kindOf(before.type);
      const why = kind === "sleep" ? "asleep" : kind === "wait" || kind === "approval" ? "waiting for the owner" : "nothing ran";
      items.push({ kind: "gap", key: `g${e.seq}`, seq: e.seq - 0.5, seconds: e.at_sim - before.at_sim, why, run_id: e.run_id });
    }
    last.set(who, e);
    const mark = kindOf(e.type);
    if (!isPhase(e.type) && mark !== "other") items.push({ kind: "mark", key: `m${e.seq}`, seq: e.seq, event: e, mark });
  }
  items.sort((a, b) => a.seq - b.seq);
  return items.filter((i) => passes(i, filter) && (!q || text(i).includes(q)));
}
const TROUBLE = /crash|kill|unknown|refus|fail|stuck|denied|twice|fenced|stale|error/;
function passes(i: Item, f: Filter): boolean {
  if (f === "all") return true;
  if (i.kind === "step") {
    const b = i.step.badges.join(" ").toLowerCase();
    if (f === "trouble") return TROUBLE.test(b) || i.step.phases.some((p) => p.status === "fail" || p.status === "unknown");
    if (f === "waits") return /approval|wait|sleep|woke|park/.test(b);
    if (f === "compaction") return /compact/.test(b);
    return i.step.phases.some((p) => p.name === "perform" && p.status !== "skipped");
  }
  if (i.kind === "gap") return f === "waits";
  if (i.kind === "event") return true;
  if (f === "trouble") return MARKS[i.mark].tone !== "plain" && i.mark !== "wait" && i.mark !== "approval";
  if (f === "waits") return ["sleep", "wake", "wait", "approval"].includes(i.mark);
  if (f === "compaction") return i.mark === "compaction";
  return false;
}
function text(i: Item): string {
  if (i.kind === "step") return `step ${i.step.step} ${i.step.title} ${i.step.badges.join(" ")} ${i.run_id}`.toLowerCase();
  if (i.kind === "gap") return `${i.why} gap`;
  return `${i.event.type} ${i.event.summary} ${i.event.actor}`.toLowerCase();
}

// Where each event sits on the overview. Steps last seconds and sleeps last days, so the
// width of a stretch is the logarithm of its simulated length: a long sleep is wide, not endless.
export type Axis = { seqs: number[]; x: Float64Array };
export function buildAxis(events: LabEvent[]): Axis {
  const x = new Float64Array(events.length);
  let sum = 0;
  events.forEach((e, i) => {
    if (i) sum += 0.12 + Math.log1p(Math.max(0, e.at_sim - events[i - 1]!.at_sim));
    x[i] = sum;
  });
  if (sum) for (let i = 0; i < x.length; i++) x[i]! /= sum;
  return { seqs: events.map((e) => e.seq), x };
}
function firstIndex(n: number, ok: (i: number) => boolean): number {
  let lo = 0, hi = n;
  while (lo < hi) { const mid = (lo + hi) >> 1; if (ok(mid)) hi = mid; else lo = mid + 1; }
  return lo;
}
export const xOf = (axis: Axis, seq: number) => (axis.seqs.length ? axis.x[Math.min(axis.seqs.length - 1, firstIndex(axis.seqs.length, (i) => axis.seqs[i]! >= seq))]! : 0);
export function seqAt(axis: Axis, x: number): number {
  const i = Math.min(axis.seqs.length - 1, firstIndex(axis.seqs.length, (k) => axis.x[k]! >= x));
  return i > 0 && x - axis.x[i - 1]! < axis.x[i]! - x ? axis.seqs[i - 1]! : (axis.seqs[i] ?? 0);
}

export type Bar = { run_id: string; worker: string; step: number; from: number; to: number };
export const isWorker = (actor: string) => /^w(orker)?[-_ :]?\w*\d\w*$/i.test(actor);
export function buildBars(events: LabEvent[]): Bar[] {
  const bars: Bar[] = [];
  const open = new Map<string, Bar>();
  for (const e of events) {
    if (!e.run_id || !e.step || !isWorker(e.actor)) continue;
    const key = `${e.run_id}/${e.actor}`;
    const bar = open.get(key);
    if (bar && bar.step === e.step) bar.to = e.seq;
    else { const next = { run_id: e.run_id, worker: e.actor, step: e.step, from: e.seq, to: e.seq }; bars.push(next); open.set(key, next); }
  }
  return bars;
}

// The world as it was: rows that did not exist yet are hidden, and the bank gets its money back.
export function worldAt(world: World, now: number | null): World {
  if (now === null) return world;
  const cut = (rows: WorldRow[]) => rows.filter((r) => r.at_sim <= now);
  const later = world.bank.filter((r) => r.at_sim > now).reduce((a, r) => a + (Number(r.amount) || 0), 0);
  return { ...world, bank: cut(world.bank), mail: cut(world.mail), texts: cut(world.texts), orders: cut(world.orders), inbox: cut(world.inbox), documents: cut(world.documents), bank_balance: world.bank_balance === null ? null : world.bank_balance + later };
}
// The same effect standing twice in a service, found in the service's own rows, not in the trace.
const SAME: Record<string, string[]> = { bank: ["payee", "amount", "ref"], mail: ["to", "subject", "ref"], texts: ["to", "text"] };
export function twiceIn(service: string, rows: WorldRow[]): Set<string> {
  const fields = SAME[service];
  const out = new Set<string>();
  if (!fields) return out;
  const seen = new Map<string, string>();
  for (const r of rows) {
    const key = JSON.stringify(fields.map((f) => r[f] ?? null));
    const first = seen.get(key);
    if (first) { out.add(first); out.add(r.id); } else seen.set(key, r.id);
  }
  return out;
}

// Two runs side by side: what each step did, without ids that always differ.
export type Did = { title: string; ops: string; reply: string | null };
export const did = (d: StepDetail | null): Did | null => d && { title: d.title, ops: JSON.stringify(d.ops.map((o) => [o.tool, o.args])), reply: d.call?.reply_ref ?? null };
export const differs = (a: Did | null, b: Did | null) => !a || !b || a.ops !== b.ops || a.title !== b.title;

export function runWord(r: RunRow): string {
  return { ready: "Ready", running: "Running", parked: "Asleep", needs_you: "Needs you", done: "Done", failed: "Failed", cancelled: "Cancelled" }[r.state] ?? r.state;
}
