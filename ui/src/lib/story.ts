// The line of what happened: steps, and the events between them that a person should notice.
// Pure functions from the event log. No fetching and no React here, so they are easy to test.
import type { LabEvent, RunDetail, StepSummary } from "../api/types.ts";
import { span } from "./format.ts";
import { callsOf, named, readings, tell, who, type Call, type Did, type Icon, type Tone } from "./words.ts";

export type Row = {
  key: string; seq: number; run: string; icon: Icon; text: string; small: string; tone: Tone;
  steps: StepSummary[]; // one step, or several of the same kind folded into one; empty for an event
  did: Did[]; calls: Call[];
  at: number; to: { step: number; part: Part } | null; // where a press leads
};
export type Part = "saw" | "chose" | "happened" | "saved";
export type Told = Map<string, Call[]>; // calls of steps whose events are elsewhere: a fork's past belongs to its parent

const SERVICE: Record<string, string> = { bank: "bank", mail: "mail", texts: "text", orders: "order", inbox: "inbox", documents: "document" };
const POINT: Record<string, string> = { after_claim_pause: "right after it took the job", before_intent: "before it wrote down what it was about to do", after_intent: "right before it sent anything", service_committed_no_reply: "after the other side did it, before it heard", reply_not_saved: "before it saved the answer", after_result: "after the answer was saved", mid_compaction: "while it squeezed its memory", before_checkpoint: "before the step was saved" };

type Mark = { icon: Icon; text: string; small?: string; tone?: Tone; part?: Part; early?: boolean };
// One event, as a person would say it. Most events are quiet: they are inside a step.
function mark(e: LabEvent, mine: LabEvent[], i: number, guards: Record<string, boolean>): Mark | null {
  const same = () => mine.filter((x) => x.step === e.step);
  const rest = () => mine.slice(i + 1).filter((x) => x.step === e.step);
  const s = e.summary;
  switch (e.type) {
    case "worker.crashed": return { icon: "x", text: "The worker crashed", small: /NoneType/.test(s) ? "the page had no text, and our code did not expect that" : /DoesNotFit/.test(s) ? "the journal names a tool that this program does not have" : "on an error of its own", tone: "bad", part: "happened" };
    case "alarm.rang": return { icon: "clock", text: "The alarm rang", small: s.replace(/^Scheduler (\w) rang for (\w+ \d+ \w+ \d\d:\d\d):\d\d/, "scheduler $1, for $2").replace("2 time(s) before it were missed, and the rule is: skip them", "Two times before it were missed, and are skipped") };
    case "alarm.kept": return { icon: "key", text: "The alarm rang again", small: `scheduler ${/^Scheduler (\w)/.exec(s)?.[1]}, for the same time. It has its run, so nothing was started` };
    case "fault.empty_page": return { icon: "file", text: "A page came without its text", tone: "warn", part: "happened" };
    case "run.set_back": return { icon: "clock", text: "It waits before the next try", small: `${/in (\d+ s)/.exec(s)?.[1]}, and the others may work`, part: "happened" };
    case "run.shelved": return { icon: "stop", text: "Put on the shelf", small: `${/^(\d+)/.exec(s)?.[1]} workers in a row crashed on it`, tone: "warn", part: "happened" };
    case "undo.started": return mine.slice(0, i).some((x) => x.type === "undo.started") ? null : { icon: "over", text: "It takes the job back", small: `${/(\d+) thing/.exec(s)?.[1]} things were done, and the newest goes first`, tone: "warn", part: "happened" };
    case "undo.done": return { icon: e.status === "ok" ? "done" : "warn", text: e.status === "ok" ? "Everything was taken back" : "Taken back, but not right", small: named(/WRONG: .*?, but (.*?)(?:\. WRONG|$)/.exec(s)?.[1] ?? /(\d+ message.*)/.exec(s)?.[1] ?? ""), tone: e.status === "ok" ? "" : "bad", part: "happened" };
    case "program.released": return { icon: "file", text: "A new program went live", small: "one tool has another name, and there is a step more", tone: "warn" };
    case "program.chosen": { const m = /Program (\d+) takes the run\. It began with program (\d+)/.exec(s); return m && { icon: "key", text: m[1] === m[2] ? `Program ${m[1]} goes on with it` : `Program ${m[1]} took the run`, small: m[1] === m[2] ? "the one it began with" : `it began with program ${m[2]}`, part: "happened" }; }
    case "fault.kill": case "worker.kill":
      return { icon: "x", text: "The worker was killed", small: e.type === "worker.kill" ? "by you" : (POINT[/ at (\w+)\./.exec(s)?.[1] ?? ""] ?? ""), tone: "bad", part: "happened" };
    case "fault.freeze": case "worker.freeze":
      return { icon: "ice", text: "The worker froze", small: "it does not move, and nobody is told", tone: "bad", part: "happened" };
    case "worker.thaw": return { icon: "ice", text: "The frozen worker woke up", small: "it still thinks the job is its own", tone: "warn" };
    case "lease.refused": return { icon: "no", text: "The late worker was turned away", small: "another one has the job now", tone: "warn", part: "happened" };
    case "phase.claim": {
      if (!/took over/.test(s)) return null;
      const next = rest(), settled = next.find((x) => /^Settled/.test(x.summary)), kept = next.some((x) => x.type === "phase.result" && x.status === "skipped");
      const first = same().find((x) => x.type === "phase.intent");
      const late = first && e.at_sim - first.at_sim >= 86400;
      const small = next.some((x) => /simply done again/.test(x.summary)) ? "it did the last thing again, without looking"
        : kept && !/bank_refund/.test(settled?.summary ?? "") ? "it read the saved answer, and did nothing twice"
          : /find in outbox/.test(settled?.summary ?? "") ? "it looked in the outbox before it did anything"
            : /bank_refund/.test(settled?.summary ?? "") ? (!guards.idempotency_keys ? "it asked for the money back with a new key, so the bank cannot know an earlier try" : late ? "it looked at the bank first, before it took anything back" : "it asked the bank again to pay it back, with the same key") : /bank_pay/.test(settled?.summary ?? "") ? (!guards.idempotency_keys ? "it sent the payment with a new key, so the bank cannot know an earlier try" : late ? "it looked at the bank first, before it paid anything" : "it asked the bank again, with the same key") : next.some((x) => /^Settled \(settle say\)/.test(x.summary)) ? "it could not find out if you got the answer" : guards.journal === false ? "nobody had written that it was about to act, so it did the last thing again" : "it goes on from the last saved line";
      return { icon: "over", text: "A new worker took over", small, part: "happened" };
    }
    case "phase.compact": { const m = /(\d+) -> (\d+) tokens/.exec(s); return m && { icon: "squeeze", text: "Memory squeezed", small: `${Number(m[1]).toLocaleString("en-GB")} to ${Number(m[2]).toLocaleString("en-GB")} tokens`, part: "saw", early: true }; }
    case "fault.lost_reply": return { icon: "ask", text: "The reply got lost", small: `the ${SERVICE[s.split(" ")[0]!] ?? ""} service did it, and never answered`, tone: "warn", part: "happened" };
    case "fault.says_ok_does_nothing": return { icon: "warn", text: `The ${SERVICE[s.split(" ")[0]!] ?? ""} service said OK, and did nothing`, small: "the agent cannot tell", tone: "warn", part: "happened" };
    case "fault.slow": return { icon: "clock", text: "A call took six minutes", small: "long enough for the cache to run out", tone: "warn", part: "saw" };
    case "fault.error_500": {
      const all = same().filter((x) => x.type === e.type);
      return all[0] === e ? { icon: "warn", text: `The ${SERVICE[s.split(" ")[0]!] ?? ""} service failed${all.length > 1 ? ` ${all.length} times` : ""}`, tone: "warn", part: "happened" } : null;
    }
    case "breaker":
      if (/: open/.test(s)) return { icon: "stop", text: "Stopped calling the service", small: /probe/.test(s) ? "that one call failed too" : /because (.*)/.exec(s)?.[1] ?? "", tone: "warn", part: "happened" };
      return /half open/.test(s) ? { icon: "look", text: "Let one call through, to look" } : { icon: "done", text: "The service works again" };
    case "phase.check":
      if (e.status !== "fail" || /^Step limit/.test(s)) return null;
      if (/^STUCK/.test(s)) return { icon: "over", text: "It was going in circles", small: `${/last (\d+) steps/.exec(s)?.[1] ?? "The last"} steps brought nothing new, so it was told`, tone: "warn", part: "happened" };
      return { icon: "warn", text: /rule is broken/.test(s) ? "A rule was broken" : "It said done, and it was not", small: finding(s), tone: "bad", part: "happened" };
    case "budget.refused": { const m = /\$(-?[\d.]+) free/.exec(s); return { icon: "money", text: "Out of money", small: Number(m?.[1]) < 0 ? "the limit was already broken" : "stopped before the call went out", tone: "bad", part: "happened" }; }
    case "run.failed": if (/^The job cannot be done/.test(s)) return { icon: "stop", text: mine.some((x) => x.type === "undo.done" && x.status === "ok" && !/message\(s\) went out/.test(x.summary)) ? "Not done, all taken back" : "The job was not done", small: /ERROR \d+: (.*?)\./.exec(s)?.[1] ?? "" }; return same().some((x) => x.type === "budget.refused") ? null : { icon: "stop", text: "Gave up", small: s.replace("Step limit of", "the limit of").replace(" reached", " steps was reached"), tone: "bad" };
    case "run.done": { const m = /Done: (\d+) of (\d+) checks/.exec(s); const all = m?.[1] === m?.[2]; if (mine.slice(i).some((x) => x.type === "job.session")) return { icon: "done", text: "This shift is over", small: "the job goes on" }; if (mine.slice(0, i).some((x) => x.type === "run.done")) return { icon: "warn", text: "Finished a second time", small: "the late worker went through it again", tone: "bad" }; return { icon: all ? "done" : "warn", text: all ? "Finished" : /You were told about the rest: ([^;]*: 0 payment\(s\)[^;]*(; |$))+$/.test(s) ? "Finished, without the payment that you refused" : "Finished, but not everything is right", small: m && m[2] !== "0" ? `${m[1]} of ${m[2]} checks hold in the shop` : m ? "" : "nobody checked", tone: all ? "" : "warn" }; }
    case "run.cancelled": return { icon: "stop", text: "You stopped it" };
    case "run.woke": {
      const asleep = mine.slice(0, i).findLast((x) => x.type === "run.parked");
      const from = /mail \S+ from (\S+) came/.exec(s)?.[1];
      return { icon: "sleep", text: asleep ? `Slept ${span(e.at_sim - asleep.at_sim)}` : "Woke up", small: from ? `then ${who(from)} answered` : asleep ? "then it was time" : "it was planned for now" };
    }
    case "run.parked": {
      const wakes = /Wakes at (.*?) at the latest/.exec(s);
      if (!wakes || mine.slice(i + 1).some((x) => x.type === "run.woke")) return null;
      return { icon: "sleep", text: "Asleep now", small: "nothing runs, and nothing is paid for" };
    }
    case "volume.lost": return { icon: "x", text: "The disk was lost", small: "the journal is still there", tone: "bad" };
    case "volume.wake": return /They agree/.test(s) ? null : { icon: "file", text: "The disk came back from an old copy", small: "the journal knew more, so the missing lines were written again", tone: "warn", part: "happened" };
    case "memory.put_back": return { icon: "memory", text: "Lost notes were put back", small: s.replace("line(s)", "lines").replace(/^1 lines were/, "1 line was"), tone: "warn" };
    case "memory.refused": case "tidy.refused": return { icon: "no", text: "A change to its notes was refused", small: s, tone: "warn" };
    // Helpers are many. While they work there is one line that counts, and at the end one line that sums up.
    case "dispatch.ended": if (mine.some((x) => /helpers_start/.test(x.summary))) return helpers(mine, i); return /: failed/.test(s) ? { icon: "warn", text: "The worker failed", small: "it ended before the work was done", tone: "warn" } : { icon: "work", text: "The worker reported back" };
    case "helpers.ended": return { ...helpers(mine.slice(0, i), i - 1, true)!, part: "saw", early: true };
    // A long job is many short runs. What one leaves for the next stands at its end.
    case "job.planned": return { icon: "file", text: "Wrote down what done means", small: s.replace(/^\d+ items\. Done means: /, ""), part: "happened" };
    case "job.note": return { icon: "file", text: "Left a note for the next shift", small: named(s), part: "happened" };
    case "job.checked": return { icon: e.status === "ok" ? "done" : "warn", text: e.status === "ok" ? "The checker found every item right" : "The checker sent it back", small: named(s.replace(/ hold\. FAIL /, " are right. Not this one: ").replace(/ hold\.$/, " are right").replace(" | it is", ": it is").replace(/, version \d+/g, "")), tone: e.status === "ok" ? "" : "warn", part: "happened" };
    case "job.session": return { icon: "over", text: `Next comes ${/next is a checker/.test(s) ? "a checker, who does not know what the worker thinks" : "a new worker, who knows only what was handed over"}` };
    case "job.done": return { icon: /Nobody looked/.test(s) ? "warn" : "done", text: "The job is done", small: /Nobody looked/.test(s) ? "the shift says so, and nobody looked" : "the checker looked at every item, and all are right", tone: /Nobody looked/.test(s) ? "warn" : "" };
    case "job.needs_you": return { icon: "warn", text: "The job needs you", small: s.replace(/^\S+ is needs_you\. /, ""), tone: "warn" };
    case "skill.judged": if (e.status !== "ok") return { icon: "no", text: "The new skill was refused", small: s.replace(/^[^.]*\. /, ""), tone: "warn" }; else { const m = /(\d+) fixed, (\d+) broken/.exec(s); return m && e.status === "ok" ? { icon: "done", text: "The new skill passed the gate", small: `${m[1]} more requests go right, ${m[2] === "0" ? "none goes wrong" : `${m[2]} go wrong`}` } : null; }
    case "digest.refused": return { icon: "no", text: "A line of a helper was not believed", small: s.replace(/^r\d+: /, "").replace(/^(\S+): the helper never read \1/, "it never read $1"), tone: "warn" };
    case "heads.counted": { const m = /(\d+) heads, (\$[\d.]+): ([\d,]+) new tokens.*had ([\d,]+)/.exec(s); return m && { icon: "money", text: `The price of ${m[1]} heads: ${m[2]}`, small: `${m[3]} new tokens, and the fullest prompt had ${m[4]}` }; }
    case "dispatch.refused": return { icon: "no", text: "A late report was refused", small: s, tone: "warn" };
    case "bot.file_edited": return { icon: "file", text: "You changed a file", small: s.split(" ")[0]!.replace(/:$/, "") };
    case "bot.update_told": return { icon: "file", text: "Was told what changed", small: s.split(":")[0]!, part: "saw", early: true };
    case "receipts.cleared": return { icon: "squeeze", text: "It will be told its files again", small: "a squeeze may have dropped them" };
    case "reply.silent": return { icon: "chat", text: "Had nothing to say" };
    case "reply.unknown": return { icon: "ask", text: "A reply may not have arrived", small: "it is not sent again by itself", tone: "warn" };
  }
  return null;
}
function helpers(mine: LabEvent[], i: number, all = false): Mark | null {
  const ended = mine.filter((x) => x.type === "dispatch.ended"), failed = ended.filter((x) => /: failed/.test(x.summary)).length;
  if (!all && (mine[i] !== ended.at(-1) || mine.some((x) => x.type === "helpers.ended"))) return null;
  return { icon: "work", text: all ? "The helpers reported back" : `${ended.length} helpers have reported back`, small: failed ? `${failed} of them ran out before it was done` : "", tone: failed ? "warn" : "" };
}
export const plainKey = (s: string) => s.replace(/\bbank:(?=\S)/g, "the account of ").replace(/(the account of [^=]+) = /, "$1 is ");
export function finding(s: string): string {
  const all = [...s.matchAll(/NOT DONE: (.*?)\. Found: (.*?)(?:\. |\.?$)/g)].map(([, want, got]) => {
    const n = /^\d+/.exec(got!)?.[0], mail = /a mail to (\S+) is in the outbox, (\d+)/.exec(want!), paid = /^(\S+) is paid once/.exec(want!);
    return paid ? `${paid[1]} was paid ${n} times` : mail ? `${mail[2] === "1" ? "one mail" : `${mail[2]} mails`} to ${who(mail[1]!)} was asked for, and the outbox has ${n === "0" ? "none" : n}` : /^one text/.test(want!) ? `one text was asked for, and ${n} went out` : named(`${want}, but found ${got}`);
  });
  return all.length ? all.join("; ") : named(s.replace(/^A rule is broken: /, "").replace(/^.*?checks fail: /, "").replace(/\b[OP]-\d+ to /, "one went to ")).replace(/nothing is paid twice: (\S+) (£\S+) x(\d)/, "$1 was paid $3 times").replace(/: got /, ", and got ");
}

export function buildLine(r: RunDetail, events: LabEvent[], guards: Record<string, boolean>, told?: Told): Row[] {
  const run = r.run.id;
  // What the job says between two shifts belongs to no run. It is shown at the end of the shift before it.
  let last: string | null = null;
  const mine = events.filter((e) => { if (e.run_id) last = e.run_id; return e.run_id === run || (!e.run_id && last === run && e.type.startsWith("job.")); });
  const inStep = new Map<number, LabEvent[]>();
  for (const e of mine) if (e.step !== null) inStep.set(e.step, [...(inStep.get(e.step) ?? []), e]);
  const rows: Row[] = [];
  const start = mine[0]?.seq ?? 0;
  for (const s of r.steps) {
    const calls = (s.inherited_from && told?.get(`${run}/${s.step}`)) || callsOf(inStep.get(s.step) ?? []);
    const did = tell(calls, s.title);
    // The title of a step is cut to one line; the message itself is whole.
    if (calls.some((c) => c.tool === "say") && did.icon === "chat") did.small = plainKey(inStep.get(s.step)?.find((e) => e.type === "message")?.summary ?? did.small);
    // Until the answer is read, the title of a step is the engine's last word, and that is not for people.
    if (!calls.length && did.icon === "note" && !s.phases.some((p) => p.name === "decide")) { did.text = s.phases.some((p) => p.name === "send") ? "Thinking" : "Getting ready"; did.small = ""; }
    const a = did.kind === "ask" && r.approvals.find((x) => x.step === s.step);
    if (a) did.small = whoSaid({ open: "waiting for your answer", approved: "you said yes", used: "you said yes", denied: "you said no", expired: tooLate(events, a.id) ? "your answer came too late" : "the question ran out", landed: "you said it happened", not_landed: "you said it did not", answered: "you answered" }[a.state], a);
    if (did.kind === "end") { const bad = r.approvals.some((x) => x.step === s.step) || s.badges.includes("check failed"); did.small = bad ? "but it was not" : ""; }
    // A fork's inherited steps have numbers from another log, so they are put before its own.
    rows.push({ key: `${run}/${s.step}`, seq: s.inherited_from ? start - 1000 + s.step : s.first_seq, run, icon: did.icon, text: did.text, small: did.small, tone: did.tone, steps: [s], did: [did], calls, at: s.at_sim, to: { step: s.step, part: "saw" } });
  }
  const dead = new Set<string>();
  mine.forEach((e, i) => {
    const m = mark(e, mine, i, guards);
    if (!m) return;
    // The event names a run. People know it as "Helper 4", counted in the order in which the helpers began.
    if (e.type === "digest.refused") { const n = events.filter((x) => x.type === "run.created" && x.run_id !== run).findIndex((x) => x.run_id === /^r\d+/.exec(e.summary)?.[0]); if (n >= 0) m.text = m.text.replace("a helper", `Helper ${n + 1}`); }
    if (m.icon === "x" && /w-\d+/.test(e.summary)) { const w = /w-\d+/.exec(e.summary)![0]; if (dead.has(w)) return; dead.add(w); } // two events tell one death
    const first = e.step !== null && r.steps.find((s) => s.step === e.step)?.first_seq;
    rows.push({ key: `e${e.seq}`, seq: m.early && first ? first - 0.5 : e.seq, run, icon: m.icon, text: m.text, small: m.small ?? "", tone: m.tone ?? "", steps: [], did: [], calls: [], at: e.at_sim, to: e.step ? { step: e.step, part: m.part ?? "happened" } : null });
  });
  return rows.sort((a, b) => a.seq - b.seq);
}

// Steps of the same quiet kind, one after the other, become one row that can be opened.
export function fold(rows: Row[]): Row[] {
  const out: Row[] = [];
  for (const r of rows) {
    const kind = r.did[0]?.kind, last = out.at(-1);
    const quiet = (kind === "read" || kind === "search") && !r.tone && !/^Started/.test(r.text);
    if (quiet && last?.steps.length && last.did.at(-1)!.kind === kind && !last.tone && !/^Started/.test(last.text)) {
      last.steps = [...last.steps, ...r.steps]; last.did = [...last.did, ...r.did]; last.calls = [...last.calls, ...r.calls];
      last.text = kind === "search" ? "Searched the documents" : gist(last.calls);
      last.small = `${last.steps.length} steps${kind === "search" && last.did.every((d) => /nothing/.test(d.small)) ? ", nothing found" : ""}`;
      last.icon = kind === "search" ? "search" : last.calls.some((c) => c.tool === "doc_read") ? "doc" : last.icon;
    } else out.push({ ...r });
  }
  return out;
}
function gist(calls: Call[]): string {
  const docs = calls.some((c) => c.tool === "doc_read"), mails = calls.some((c) => c.tool === "inbox_read");
  return docs && mails ? "Read mails and invoices" : docs ? "Read documents" : mails ? "Read the mail" : "Looked things up";
}

// The same work in the chat: shorter still, with payments added up.
export type Act = { kind: "act"; key: string; seq: number; icon: Icon; text: string; more: string; from: number; to: number; run: string; tone: Tone };
export function buildActs(rows: Row[]): Act[] {
  const out: (Act & { group: string; calls: Call[]; sum: number; n: number })[] = [];
  let broke = false; // a question or a sleep in between: what comes after it is a new line
  for (const r of rows) {
    const d = r.did[0], step = r.steps[0]?.step ?? 0;
    if (!d) { if (r.icon === "sleep" && /^Slept/.test(r.text)) out.push({ kind: "act", key: r.key, seq: r.seq, icon: "sleep", text: r.text, more: `, ${r.small}`, from: 0, to: 0, run: r.run, tone: "", group: "", calls: [], sum: 0, n: 0 }); continue; }
    if (d.kind === "ask" || d.kind === "note" || d.kind === "wait" || d.icon === "chat") { broke ||= d.kind !== "note"; continue; } // the card, the reply or the sleep says it
    const group = d.kind === "read" || d.kind === "pay" || d.kind === "search" ? d.kind : "";
    const last = out.at(-1);
    if (group && last?.group === group && !broke) { last.to = step; last.calls.push(...r.calls); last.sum += d.amount; last.n += 1; }
    else out.push({ kind: "act", key: r.key, seq: r.seq, icon: d.kind === "pay" ? "done" : r.icon, text: r.text, more: r.small ? `, ${r.small}` : "", from: step, to: step, run: r.run, tone: r.tone, group, calls: [...r.calls], sum: d.amount, n: 1 });
    broke = false;
    const a = out.at(-1)!;
    if (a.group === "read") { const read = readings(a.calls); a.text = read === "something" ? a.text : `Read ${read}`; a.more = ""; a.icon = a.calls.some((c) => c.tool === "doc_read") ? "doc" : a.icon; }
    if (a.group === "pay" && a.n > 1) { a.text = `Paid ${a.n} invoices`; a.more = `, £${a.sum.toLocaleString("en-GB", { minimumFractionDigits: 2 })} in all`; }
    if (a.group === "search" && a.n > 1) { a.text = `Searched ${a.n} times`; a.more = ", nothing found"; }
  }
  return out;
}

// In a run of the stress page the test answers the questions, so there "you" would be wrong.
export const whoSaid = (words: string, a: { by: string | null } | null | undefined | false) => a && a.by === "test" ? words.replace(/^You /, "The test ").replace(/^you /, "the test ") : words;

// A question that ran out: did somebody answer after that, or nobody at all?
export const tooLate = (events: LabEvent[], id: string) => events.some((e) => e.type === "approval.decided" && e.actor === "owner" && e.summary.startsWith(`${id}: expired`));

// Where a tired person should look first.
const STARS = [/crash/, /frozen/, /check failed/, /denied/, /unknown/, /compacted/, /out of money/, /circuit/, /approval/, /cache broke/];
export function star(steps: StepSummary[]): number | null {
  for (const re of STARS) { const hit = steps.find((s) => s.badges.some((b) => re.test(b))); if (hit) return hit.step; }
  return steps.at(-1)?.step ?? null;
}
export const stepWith = (r: RunDetail | null | undefined, badge: string) => r?.steps.find((s) => s.badges.includes(badge))?.step ?? null;
