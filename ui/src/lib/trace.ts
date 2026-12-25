// The run as a tree with times: steps, the parts inside a step, and the events between them.
// Built from the event log only. A step that was interrupted is shown once for each worker that had it,
// because "who did it" and "who only read it back" is the whole point of a journal.
import type { LabEvent, RunDetail, StepDetail, StepSummary } from "../api/types.ts";
import { num } from "./format.ts";
import { fold, type Part, type Row } from "./story.ts";
import { callsOf, named, tell, type Call, type Did, type Tone } from "./words.ts";

export type Kind = "model" | "tool" | "person" | "system";
export const KINDS: Record<Kind, string> = { model: "Model", tool: "Shop and files", person: "You", system: "Engine" };
// `back`: read from the journal, not done again. `wait`: nothing was done, time only passed.
export type Piece = { key: string; kind: Kind; text: string; small: string; from: number; to: number; back?: boolean; wait?: boolean; bad?: boolean; asked?: boolean };
export type Span = { type: "step"; key: string; seq: number; run: string; step: StepSummary; text: string; small: string; said: string; kind: Kind; tone: Tone; from: number; to: number; worker: number; by: string; pieces: Piece[]; cost: number | null; back: boolean; tries: number; last: boolean; did: Did };
export type Many = { type: "many"; key: string; seq: number; text: string; small: string; kind: Kind; spans: Span[] };
export type Happening = { type: "event"; key: string; seq: number; text: string; small: string; look: "bad" | "ok" | "sleep" | "warn" | ""; at: number; to: { step: number; part: Part } | null };
export type Item = Span | Many | Happening;

const SERVICE: Record<string, string> = { bank_pay: "Bank", bank_refund: "Bank", van_book: "The van", message_send: "Texts", mail_send: "Mail", text_send: "Texts", inbox_list: "Inbox", inbox_read: "Inbox", doc_read: "Documents", doc_search: "Documents", order_get: "Orders", order_set: "Orders", supplier_list: "Suppliers", file_append: "Its files", file_read: "Its files", say: "Chat", ask_owner: "You", start_worker: "Workers", skill_read: "The shelf", skill_write: "The shelf" };
const kindOf = (d: Did, calls: Call[]): Kind => (d.kind === "ask" || d.icon === "chat" ? "person" : d.kind === "wait" || d.kind === "end" ? "system" : calls.length ? "tool" : "model");
const lower = (s: string) => s.charAt(0).toLowerCase() + s.slice(1);

// One call as a line inside a step: who answered, and with what.
function callLine(tool: string, line: string, state: Call["state"]): string {
  const at = SERVICE[tool], money = /£[\d,]+\.\d\d/.exec(line)?.[0], id = /^(?:MAIL|DOCUMENT|ORDER) (\S+?):? ?(?:$|\||:|\s)/.exec(line);
  if (state === "failed") return `${at ?? "It"}: ${/NOT SENT/.test(line) ? "not called, still down" : /^ERROR 422: /.test(line) ? `it said no, ${line.replace(/^ERROR 422: /, "")}` : "gave up"}`;
  if (tool === "bank_pay" && money) return `Bank: ${money}`;
  if (tool === "inbox_read" && id) return `Inbox: mail ${id[1]!.replace(/:$/, "")}`;
  if (tool === "doc_read") return `Documents: ${/: Invoice (\S+)/.exec(line)?.[1]?.replace(/^/, "invoice ") ?? id?.[1]?.replace(/:$/, "") ?? "one read"}`;
  if (tool === "plan_set") return "Wrote its plan";
  if (tool === "inbox_list") return "Inbox: the list of mails";
  if (tool === "file_append") return "Its files: a line in the ledger";
  if (tool === "supplier_list") return "Suppliers: the register";
  const text = tell([{ tool, line, state, because: "" }], tool.replaceAll("_", " ")).text;
  return at && at !== "You" ? `${at}: ${lower(text)}` : text;
}
const SETTLED: Record<string, string> = { "settle unknown": "asked again, with the same key", "find in outbox": "found in the outbox, not sent again", "settle refund": "asked again, with the same key", "settle say": "nobody can know, so it is not sent again" };

// The parts of one attempt. Quiet phases stay out: they take no time, and the tab "Did" lists them all.
function piecesOf(evs: LabEvent[], key: string, end: number, cut: boolean, keys: boolean, late: boolean): Piece[] {
  const out: Piece[] = [];
  const add = (p: Omit<Piece, "key">) => out.push({ key: `${key}:${out.length}`, ...p });
  let send: LabEvent | null = null, squeeze: LabEvent | null = null, call: { tool: string; at: number } | null = null;
  for (const e of evs) {
    const s = e.summary, at = e.at_sim;
    if (e.type === "phase.compact") {
      const m = /(\d+) -> (\d+) tokens/.exec(s), open = out.at(-1);
      if (/^Asking/.test(s)) squeeze = e;
      else if (squeeze) { add({ kind: "model", text: "Wrote a summary", small: "", from: squeeze.at_sim, to: at, asked: true }); squeeze = null; }
      if (m && open) out.at(-1)!.small = `${num(Number(m[1]))} to ${num(Number(m[2]))} tokens`;
    } else if (e.type === "phase.send") send = e;
    else if (e.type === "phase.decide") {
      if (e.status === "skipped") add({ kind: "system", text: "Read back the choice", small: "no tokens", from: at, to: at, back: true });
      else if (send) add({ kind: "model", text: "Asked the model", small: `${num(Number(/(\d+) tokens/.exec(send.summary)?.[1] ?? 0))} tokens`, from: send.at_sim, to: at, asked: true });
      send = null;
    } else if (e.type === "phase.gate") {
      const m = /^\w+: (ask|deny), because (.*)/s.exec(s);
      if (m) add({ kind: m[1] === "ask" ? "person" : "system", text: m[1] === "ask" ? "A rule asked for you" : "A rule stopped it", small: named(m[2]!.split(": the owner decides")[0]!.replace(/\. nobody was asked yet/, "").replace(/\.00\b/g, "")), from: at, to: at });
    } else if (e.type === "phase.intent") call = { tool: /call (\w+)/.exec(s)?.[1] ?? "", at };
    else if (e.type === "attempt") {
      const m = /Try (\d+) failed; waiting ([\d.]+) s/.exec(s), wait = Number(m?.[2] ?? 0);
      if (m) add({ kind: "system", text: `Try ${m[1]} failed`, small: wait >= 0.05 ? `waited ${wait} s` : "", from: at, to: at + wait, wait: true, bad: true });
    } else if (e.type === "phase.result" || (e.type === "phase.perform" && !evs.some((x) => x.type === "phase.result"))) {
      if (e.status === "skipped") { add({ kind: "system", text: "Read back the answer", small: "not done again", from: at, to: at, back: true }); call = null; continue; }
      const m = /^(?:Settled \((.*?)\)\. )?(\w+): (.*)/s.exec(s);
      if (!m || /^(WAITING FOR APPROVAL|DENIED)/.test(m[3]!)) { call = null; continue; }
      const state: Call["state"] = e.status === "fail" && !/^UNKNOWN/.test(m[3]!) ? "failed" : /^UNKNOWN/.test(m[3]!) ? "unknown" : "done";
      const slow = call && at - call.at > 60;
      add({ kind: ["wait", "finish", "plan_set"].includes(m[2]!) ? "system" : m[2] === "say" ? "person" : "tool", text: callLine(m[2]!, m[3]!, state), small: m[1] ? (/simply done again/.test(m[1]) ? "done again, without looking" : /^settle (unknown|refund)$/.test(m[1]) && !keys ? "sent with a new key" : m[1] === "settle refund" && late ? "looked at the bank first" : m[1] === "settle unknown" && late ? "looked at the bank first: it was paid" : (SETTLED[m[1]] ?? lower(named(m[1])))) : slow ? "the service was slow" : "", from: call?.at ?? at, to: at, bad: state === "failed", back: m[1] === "find in outbox" });
      call = null;
    } else if (e.type === "phase.checkpoint" && e.status === "ok") add({ kind: "system", text: "Saved the step", small: "", from: at, to: at });
  }
  // What was under way when the worker died, or is under way now.
  if (send) add({ kind: "model", text: "Asked the model", small: cut ? "never heard the answer" : "still thinking", from: send.at_sim, to: end, asked: true, bad: cut });
  if (call) add({ kind: "tool", text: `${SERVICE[call.tool] ?? "A call"}: ${cut ? "no answer came" : "under way"}`, small: "", from: call.at, to: end, bad: cut });
  return out;
}

const workerIn = (s: string) => /\bw-\d+/.exec(s)?.[0];
export function buildTrace(r: RunDetail, events: LabEvent[], rows: Row[], guards: Record<string, boolean> = {}): Item[] {
  const mine = events.filter((e) => e.run_id === r.run.id);
  // The lab numbers workers over all runs. Here the first worker of this run is worker 1.
  const crew = [...new Set(mine.flatMap((e) => (e.type === "phase.claim" ? (workerIn(e.summary) ?? []) : [])))];
  const thaw = mine.find((e) => e.type === "worker.thaw");
  // With the lease checked, everything that the late worker writes is refused, so no work after it woke up is its own.
  const stray = guards.lease_fencing === false;
  const byStep = new Map<number, LabEvent[]>();
  for (const e of mine) if (e.step !== null) byStep.set(e.step, [...(byStep.get(e.step) ?? []), e]);
  const out: Item[] = [];

  const spansOf = (row: Row, s: StepSummary, did: Did, calls: Call[]): Span[] => {
    const evs = byStep.get(s.step) ?? [], cuts = [0];
    evs.forEach((e, i) => { if (i && ((e.type === "phase.claim" && (/took over/.test(e.summary) || evs.slice(cuts.at(-1), i).some((x) => x.type === "worker.crashed"))) || (thaw && stray && e.seq > thaw.seq && evs[i - 1]!.seq < thaw.seq && /^phase\./.test(e.type)))) cuts.push(i); });
    const base = { type: "step" as const, run: row.run, step: s, said: named(s.title), did, tries: cuts.length };
    if (!evs.length) return [{ ...base, key: `${row.run}/${s.step}`, seq: row.steps.length > 1 ? s.first_seq : row.seq, text: did.text, small: did.small, kind: kindOf(did, calls), tone: did.tone, from: s.at_sim, to: s.at_sim, worker: 0, by: "", pieces: [], cost: s.cost, back: false, last: true }];
    const spans = cuts.map((from, i): Span => {
      const part = evs.slice(from, cuts[i + 1]), lastOne = i === cuts.length - 1, first = part[0]!;
      const work = part.filter((e) => /^(phase|attempt|fault|breaker)/.test(e.type)), start = (work[0] ?? first).at_sim, end = (work.at(-1) ?? first).at_sim;
      const late = !!thaw && stray && first.seq > thaw.seq && first.type !== "phase.claim";
      // After a day the bank has forgotten the key, so the engine looks before it pays.
      const began = evs.find((e) => e.type === "phase.intent")?.at_sim, long = began !== undefined && end - began >= 86400;
      const cut = !lastOne && !late, pieces = piecesOf(part, `${s.step}.${i}`, end, cut, guards.idempotency_keys !== false, long);
      const asked = pieces.some((p) => p.asked), again = i > 0 && !asked, some = (re: RegExp) => part.some((e) => re.test(e.summary));
      const own = i > 0 || cut ? callsOf(part) : calls, d = i > 0 || cut ? tell(own, s.title) : did;
      // With the journal on, a call that begins here was never begun before: the first worker had written nothing about it.
      const redone = pieces.some((p) => p.kind === "tool" && !p.back && !p.small);
      const text = late ? "The late worker went on" : again ? (some(/to take back, newest first/) ? "Went on taking it back" : some(/simply done again/) || (redone && guards.journal === false) ? "Did it again, without looking" : redone ? "Read back the choice, then did it" : some(/Settled \(find/) ? "Looked it up, then went on" : some(/Settled \(settle unknown/) ? (guards.idempotency_keys === false ? "Sent it with a new key, then went on" : long ? "Looked at the bank, then went on" : "Asked again, then went on") : some(/Settled \(a read/) ? "Read it again, then went on" : some(/Settled/) ? "Could not find out, and went on" : part.some((e) => e.type === "worker.crashed") ? "Read it back, and could not go on" : "Read it back, then went on") : cut && !own.length ? "Was thinking" : i > 0 && !own.length && !part.some((e) => e.type === "phase.decide") ? "Thinking" : cut && d.text === "Wrote a mail" ? "Writing a mail" : d.text;
      const who = late ? workerIn(thaw!.summary) : workerIn(mine.findLast((e) => e.type === "phase.claim" && e.seq <= (part.find((x) => x.type === "phase.claim") ?? first).seq)?.summary ?? "");
      return { ...base, key: `${row.run}/${s.step}${i ? `.${i}` : ""}`, seq: i ? (part.find((e) => e.type === "phase.claim")?.seq ?? first.seq) + 0.25 : row.steps.length > 1 ? s.first_seq : row.seq, text, small: again || late || (cut && d.kind !== "pay") ? "" : d.small, kind: again ? "system" : kindOf(d, own), tone: late || some(/simply done again/) ? "warn" : cut ? "" : d.tone, from: start, to: Math.max(end, pieces.reduce((a, p) => Math.max(a, p.to), 0)), worker: who ? crew.indexOf(who) + 1 : 0, by: who ?? "", pieces, cost: null, back: again, last: lastOne };
    });
    // The step has one price. It belongs to the attempt that asked the model.
    const paid = spans.findLast((x) => x.pieces.some((p) => p.asked)) ?? spans[0]!;
    for (const x of spans) x.cost = x === paid ? s.cost : x.back ? 0 : null;
    return spans;
  };
  for (const row of fold(rows)) {
    if (!row.steps.length) {
      const e = mine.find((x) => row.key === `e${x.seq}`), w = e && workerIn(e.summary), n = w ? crew.indexOf(w) + 1 : 0;
      const text = n ? row.text.replace(/^(The|A new|The late|The frozen) worker/, `Worker ${n}`) : row.text;
      out.push({ type: "event", key: row.key, seq: row.seq, text, small: row.small, look: row.icon === "sleep" ? "sleep" : row.tone || (row.icon === "over" && /took over/.test(row.text) ? "ok" : ""), at: row.at, to: row.to });
    } else if (row.steps.length === 1) out.push(...spansOf(row, row.steps[0]!, row.did[0]!, row.calls));
    else {
      const spans = row.steps.flatMap((s, i) => spansOf(row, s, row.did[i]!, callsOf(byStep.get(s.step) ?? [])));
      out.push({ type: "many", key: `${row.run}/${row.steps[0]!.step}+`, seq: row.seq, text: row.text, small: row.small, kind: spans[0]!.kind, spans });
    }
  }
  return out.sort((a, b) => a.seq - b.seq);
}
export const spansIn = (items: Item[]): Span[] => items.flatMap((i) => (i.type === "step" ? [i] : i.type === "many" ? i.spans : []));

// Time with the idle parts cut out. An agent that sleeps for three days and works for a minute would
// otherwise be one empty line. A cut keeps a small fixed width, so that you see that something is missing.
export type Axis = { x: (t: number) => number; stretches: { from: number; to: number; at: number }[]; gaps: { from: number; to: number; x0: number; x1: number }[] };
const LONG = 60; // one wait longer than this is cut too: a slow call of six minutes would squash all the rest
export function axisOf(pieces: { from: number; to: number }[]): Axis {
  const work = pieces.filter((p) => p.to - p.from <= LONG).sort((a, b) => a.from - b.from);
  const all: { from: number; to: number }[] = [];
  for (const p of [...work, ...pieces.filter((p) => p.to - p.from > LONG).flatMap((p) => [{ from: p.from, to: p.from }, { from: p.to, to: p.to }])].sort((a, b) => a.from - b.from)) {
    const last = all.at(-1);
    if (last && p.from - last.to <= 1) last.to = Math.max(last.to, p.to); else all.push({ from: p.from, to: p.to });
  }
  const total = all.reduce((a, s) => a + s.to - s.from, 0), n = Math.max(0, all.length - 1), gap = n ? Math.min(0.035, 0.3 / n) : 0, room = 1 - gap * n;
  let x = 0;
  const stretches = all.map((s) => { const at = x, w = total ? ((s.to - s.from) / total) * room : 0; x += w + gap; return { ...s, at, w }; });
  const gaps = stretches.slice(1).map((s, i) => { const b = stretches[i]!; return { from: b.to, to: s.from, x0: b.at + b.w, x1: s.at }; });
  return {
    stretches, gaps,
    x: (t) => {
      const i = stretches.findLastIndex((s) => s.from <= t), s = stretches[i];
      if (!s) return 0;
      if (t <= s.to) return s.at + (s.to > s.from ? ((t - s.from) / (s.to - s.from)) * s.w : 0);
      const next = stretches[i + 1], end = s.at + s.w;
      return next ? end + ((t - s.to) / (next.from - s.to)) * (next.at - end) : end;
    },
  };
}
// Seconds in which something was going on, without the time between. Somebody can move the clock by days in the
// middle of a step. That is time that passed, and nobody worked in it.
const JUMP = 3600;
export const worked = (spans: Span[]) => workingTime(spans.flatMap((s) => (s.to - s.from < JUMP ? [s] : s.pieces.filter((p) => p.to - p.from < JUMP))));
export function workingTime(spans: { from: number; to: number }[]): number {
  let sum = 0, until = -Infinity;
  for (const s of [...spans].sort((a, b) => a.from - b.from)) { if (s.to > until) { sum += s.to - Math.max(s.from, until); until = s.to; } }
  return sum;
}

// How much of all that was sent came from the cache. Every call that was paid counts, the one for a summary too, as in Explore and SQL.
export function cacheShare(all: Pick<StepDetail, "call" | "other_calls">[]): number | null {
  const sent = all.flatMap((d) => [d.call?.tokens, ...d.other_calls.map((c) => c.tokens)]).filter((t) => !!t), read = sent.reduce((a, t) => a + t.cached, 0), whole = sent.reduce((a, t) => a + t.cached + t.input + t.written, 0);
  return whole ? read / whole : null;
}
