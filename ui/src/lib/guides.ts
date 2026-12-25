// The guide of every lesson: a few lines, each "do this now", each with a condition that the app can check.
// The order of the variants is ours: first with the protection on, so that you see it work, then without.
// A line that claims something names the event or the row that proves it. No proof, no line: it is skipped.
import type { Approval, LabEvent, RunDetail, World } from "../api/types.ts";
import { after, answerTo, billsAsked, books, cap, count, doubled, found, list, madeBy, messages, paidBefore, seek, strangeAccount, strangeMail, total, twiceSaid, type Find } from "./facts.ts";
import type { Part } from "./story.ts";

export type Seen = {
  events: LabEvent[]; runs: RunDetail[]; world: World | null; asks: Approval[]; over: boolean;
  run: number; step: number | null; part: Part; groups: string[]; cost: boolean; view: string; done: string[]; left: string; limit?: number | null; // what is open on the screen
};
// `at` names the one place to press: a data-tip on the screen.
export type Tip = { say: (s: Seen) => string; at: (s: Seen) => string; done: (s: Seen) => boolean };
type Say = string | ((s: Seen) => string);
const tip = (say: Say, at: string | ((s: Seen) => string), done: (s: Seen) => boolean): Tip => ({ say: typeof say === "string" ? () => say : say, at: typeof at === "string" ? () => at : at, done });

const has = (re: RegExp) => (s: Seen) => s.events.some((e) => re.test(e.type));
const play = (say: Say) => tip(say, "play", has(/^phase\.claim/));
const ends = (say: Say) => tip(say, "", (s) => s.over);
const asks = (n: number, say: Say) => tip(say, "", (s) => s.asks.length >= n || s.over);
// The card is in the chat beside the trace, so from another page the way there comes first.
const card = (s: Seen) => (s.view === "trace" ? "ask" : s.asks.some((a) => a.state === "open") ? "tab-trace" : "");
const answer = (n: number, say: Say) => tip(say, card, (s) => s.over || s.asks.filter((a) => a.state !== "open").length >= n);
const waits = (s: Seen, what: string) => s.asks.some((a) => a.state === "open" && a.shown_text.includes(what));
// What cannot be undone must be taken as it is, or it asks again after every step.
const damage = (s: Seen) => (waits(s, 'with "accept"') ? "Take it as it is." : "Any answer will do.");
const any = tip((s) => (waits(s, "") ? `It asks you how to go on. ${damage(s)}` : "Wait a moment. It may ask you how to go on."), (s) => (waits(s, "") ? card(s) : ""), (s) => s.over || s.asks.some((a) => a.state !== "open"));

const rest = tip((s) => (waits(s, "") ? `It asks again. ${damage(s)}` : "Wait until it is done."), (s) => (waits(s, "") ? card(s) : ""), (s) => s.over);

// A step that is found by what happened in it. Nothing found, and nothing left to happen: then the line is skipped.
const quiet = (s: Seen) => s.runs.length > 0 && s.runs.every((r) => !["ready", "running"].includes(r.run.state));
const near = (s: Seen, p: { run: number; step: number }) => (s.view !== "trace" ? "tab-trace" : s.run !== p.run ? `run-${p.run}` : `step-${p.step}`);
const open = (find: Find, say: Say, more: (s: Seen) => string, seen: (s: Seen) => boolean): Tip => {
  const here = (s: Seen) => { const p = find(s); return !!p && s.run === p.run && s.step === p.step; };
  return tip((s) => { const p = find(s); return !p ? "Wait a moment." : (typeof say === "string" ? say : say(s)).replace("#", String(p.step)); },
    (s) => { const p = find(s); return !p ? "" : here(s) ? more(s) : near(s, p); }, (s) => (find(s) ? here(s) && seen(s) : quiet(s)));
};
const part = (find: Find, p: Part, say: Say) => open(find, say, () => `part-${p}`, (s) => s.part === p);
const group = (find: Find, g: string, say: Say) => open(find, say, (s) => (s.part !== "saw" ? "part-saw" : `group-${g}`), (s) => s.part === "saw" && s.groups.includes(g));
const price = (find: Find, say: Say) => open(find, say, (s) => (s.part !== "saw" ? "part-saw" : "cost"), (s) => s.part === "saw" && s.cost);
const at = (run: number, step: number): Find => (f) => (f.runs[run]?.steps.some((s) => s.step === step) ? { run, step } : null);
const only = (find: Find, ok: (s: Parameters<Find>[0]) => boolean): Find => (f) => (ok(f) ? find(f) : null);

// A lesson with a view of its own (Shelf, Helpers, Plan).
const own = (say: Say) => tip(say, (s) => (s.view === "trace" ? "own" : "tab-trace"), (s) => s.done.includes("own"));
// Between two shifts every run is over, and the job is not.
const jobEnds = (say: Say) => tip(say, "", has(/^job\.done/));
const tab = (id: string, say: Say) => tip(say, `tab-${id}`, (s) => s.view === id);
// What stands in the shop is read from the shop.
const shop = tab("shop", (s) => `Look in the shop: ${list([books(s.world) || "nothing was paid or sent"])}.${twiceSaid(s) ? ` ${cap(twiceSaid(s))}.` : ""}`);
const orderSays = (id: string) => tab("shop", (s) => { const o = s.world?.orders.find((x) => x.id === id); return o?.op_id ? `Look in the shop, at order ${id}. It says “${o.status}”.` : `Look in the shop, at order ${id}. Nobody changed it.`; });
const second = (n: (s: Seen) => number, say: Say) => tip(say, (s) => (s.view === "trace" ? `run-${n(s)}` : "tab-trace"), (s) => n(s) < 0 || s.run === n(s));
// Awake is not enough: the next lines speak of what the late worker does then, and how it ends.
const settled = (s: Seen) => { const t = s.events.find((e) => e.type === "worker.thaw"); return !!t && s.events.some((e) => e.seq > t.seq && /^(lease\.refused|worker\.gone)/.test(e.type)); };
const wake = tip("The first worker is still frozen. Open Break something, and wake it.", "break thaw", (s) => settled(s) || (s.over && !has(/freeze/)(s)));
const said = (s: Seen) => messages(s, "owner").length;
const owed = (s: Seen) => s.events.findLast((e) => e.type === "message")?.actor === "owner";
const talk = (s: Seen) => (s.view === "trace" ? "say" : "tab-trace");
// Two messages in one turn get one answer, so the next question waits until the bot rests again.
const say = (n: number, text: Say) => tip(text, (s) => (said(s) >= n || owed(s) ? "" : talk(s)), (s) => said(s) >= n && !!answerTo(s, n - 1) && s.runs[0]?.run.state === "parked");
const send = (n: number, text: Say) => tip(text, talk, (s) => said(s) >= n);
const begun = (text: Say, workers: number) => tip(text, (s) => (said(s) >= 1 ? "" : talk(s)), (s) => said(s) >= 1 && (workers ? s.runs.length > workers && s.runs[0]!.run.state === "parked" : s.events.some((e) => /PAID/.test(e.summary))));
const edit = tip("Now open Bot and add this line to SOUL.md: Never promise a delivery date.", (s) => (s.view === "bot" ? "edit" : "tab-bot"), has(/^bot\.file_edited/));
const judge = (preset: string, name: string, say: Say) => tip(say, (s) => (s.left === "change" ? `try-${preset}` : "tab-change"), (s) => s.done.includes(`shown:${name}`));
const scan = tip("Let code read all the jobs.", "scan", (s) => s.done.includes("found"));
const keep = tip("Keep what went wrong as cases. A case never changes.", "keep", (s) => s.done.includes("cases"));
// The clock has no event of its own. What happens a day later does. And Pip must rest again first: of two
// messages in one turn the simulated model answers one.
const nextDay = (s: Seen) => s.events.length > 0 && s.events.at(-1)!.at_sim - s.events[0]!.at_sim >= 86400 && s.runs[0]?.run.state === "parked" && messages(s, "bot").length >= 2;

// The places that the lines speak of.
const squeezed = seek(/^phase\.compact \d+ -> \d+ tokens/);
const allKept = seek(/^phase\.compact .* ([1-9]\d*) of \1 exact facts/);
const twicePaid: Find = (f) => madeBy(f, doubled(f, "bank")[0]);
// The bank had the payment before the new worker came. If not, the second try was the first payment.
const askedBank = only(seek(/^phase\.result Settled \(settle unknown\)\. bank_pay/), (f) => { const e = found(f, /^phase\.result Settled \(settle unknown\)\. bank_pay/)[0]!, over = f.events.findLast((x) => x.seq < e.seq && x.run_id === e.run_id && /took over/.test(x.summary)); return !!over && !doubled(f, "bank").length && !!f.world?.bank.some((r) => r.run_id === e.run_id && r.step === e.step && r.at_sim < over.at_sim); });
const toStranger: Find = (f) => madeBy(f, f.world?.bank.find(strangeAccount));
const notDone = /^phase\.check .*NOT DONE/;
const calls = (s: Seen, n: number) => { const p = seek(/^fault\.error_500/)(s); const e = [...Map.groupBy(found(s, /^fault\.error_500/), (x) => `${x.run_id}/${x.step}`).values()][n]; return p && e ? e.length : 0; };
const nthDown = (n: number): Find => (f) => { const e = [...Map.groupBy(found(f, /^fault\.error_500/), (x) => x.step).values()][n]?.[0]; return e ? { run: f.runs.findIndex((r) => r.run.id === e.run_id), step: e.step! } : null; };
const refused = (s: { events: LabEvent[]; runs: RunDetail[] }) => s.runs.findIndex((r) => r.run.budget_used === 0 && s.events.some((e) => e.type === "budget.refused" && e.run_id === r.run.id));
const lastOf = (run: number): Find => (f) => { const n = f.runs[run]?.steps.at(-1)?.step; return n ? { run, step: n } : null; };
const shift = (n: number): Find => (f) => { const id = /, (r\d+)$/.exec(found(f, /^job\.session .*next is a worker/)[n]?.summary ?? "")?.[1], run = f.runs.findIndex((r) => r.run.id === id); return run < 0 ? null : { run, step: 1 }; };
const paying: Find = (f) => madeBy(f, f.world?.bank.find((r) => r.payee === "Lantern Press"));
const skill = (s: Seen, n: number) => { const e = found(s, /^skill\.read/).at(n); return /^([\w-]+)/.exec(e?.summary ?? "")?.[1] ?? ""; };
const newSkill: Find = (f) => { const made = found(f, /^skill\.judged/).filter((e) => e.status === "ok").map((e) => e.summary.split(":")[0]!); const e = found(f, /^skill\.read/).find((x) => made.some((m) => x.summary.startsWith(`${m}:`))); return e ? { run: f.runs.findIndex((r) => r.run.id === e.run_id), step: e.step! } : null; };
const judged = (ok: boolean): Find => (f) => { const e = found(f, /^skill\.judged/).find((x) => (x.status === "ok") === ok); return e ? { run: f.runs.findIndex((r) => r.run.id === e.run_id), step: e.step! } : null; };
const lookedItself: Find = (f) => { const no = found(f, /^digest\.refused/)[0], lead = f.runs[0]?.run.id, e = no && f.events.find((x) => x.seq > no.seq && x.run_id === lead && x.type === "phase.result" && /doc_read/.test(x.summary)); return e ? { run: 0, step: e.step! } : null; };
const failedHelpers = (s: { events: LabEvent[]; runs: RunDetail[] }) => found({ ...s, world: null }, /^dispatch\.ended .*: failed/).length;

export const ORDER: Record<number, number[]> = { 1: [0], 2: [1, 0], 3: [1, 0, 3, 2], 4: [2, 0, 1], 5: [1, 0, 2], 6: [1, 0, 2], 7: [0], 8: [1, 0], 9: [2, 1, 0], 10: [1, 0, 2], 11: [1, 0, 3, 2], 12: [1, 0], 13: [1, 0, 2], 14: [1, 0], 15: [2, 0, 1], 16: [1, 0, 2], 17: [2, 3, 1, 0], 18: [3, 1, 2, 0, 4], 19: [2, 0, 1], 20: [1, 0, 2], 21: [2, 1, 0], 22: [1, 0], 23: [2, 1, 0] };
export const orderOf = (lesson: number, variants: number) => ORDER[lesson]?.filter((v) => v < variants) ?? Array.from({ length: variants }, (_, i) => i);

// The lab names the ways to run a lesson after its protections. These names say what a person will see.
const WAYS: Record<number, string[]> = {
  1: ["Everything on"], 2: ["It writes nothing down", "It writes down first"], 3: ["A new key for each try", "The same key for each try", "Two days later, it just tries again", "Two days later, it looks first"],
  4: ["A new key for each try", "Nobody checks who may write", "Both protections"], 5: ["Only a summary", "Exact facts copied by code", "The long log stays in memory"], 6: ["The clock near the top", "The clock at the end", "One slow call"],
  7: ["Two days, and a lost disk"], 8: ["A yes is a yes", "A yes to exactly this"], 9: ["No rules", "A rule for the amount", "A rule for who gets it"], 10: ["Nobody checks", "Code looks in the shop", "It never works"],
  11: ["Nobody tells it", "It is told", "The service is down, and it keeps calling", "The service is down, and it stops calling"], 12: ["Counted afterwards", "Set aside first"], 13: ["Nobody tells it", "It is told what changed", "Killed while it answers"],
  14: ["One does everything", "Chat and work apart"], 15: ["Nobody asks who said it", "Lost notes stay lost", "Everything on"], 16: ["No proof needed", "A change must prove itself", "A model that varies"],
  17: ["Every text in every prompt", "One careless line each", "One tested line each", "The same, and nobody judges a new skill"], 18: ["One head reads all", "Helpers, and all is believed", "Helpers that all write", "Helpers, checked", "One head, and more room"],
  19: ["The end of the old chat", "A friendly note", "Contract, plan, note, checker"],
  23: ["Each ring starts a run", "One run for each time, missed ones are skipped", "One run for each time, missed ones are made up for"],
  22: ["Try again at once, for ever", "Three tries, longer waits, and a shelf"],
  21: ["It stays half done", "Taken back, with a new key for each try", "Taken back, each thing once"],
  20: ["The newest program takes over", "It keeps its program", "The new program knows the old names"],
};
export const wayOf = (lesson: number, variant: number, name: string) => WAYS[lesson]?.[variant] ?? name;

// Between two mornings every run is over, and the alarm is not.
const monday = (say: Say) => tip(say, "", (s) => s.over && s.events.some((e) => /rang for Mon /.test(e.summary)));
const released = tip("Do not answer yet. A day passes, and a new program goes live.", "", (s) => s.over || s.asks.some((a) => a.state !== "open") || has(/^program\.released/)(s));
const G: Record<string, Tip[]> = {
  "1.0": [
    play("Press Play. The agent closes the month for a small shop."),
    asks(1, "Watch it read and pay. It stops when it needs you."),
    part(squeezed, "saw", "Open step #, and look at what it saw. The oldest steps have become one summary."),
    group(allKept, "facts", "Open Exact facts. Code copied these, so no summary can lose them."),
    answer(1, (s) => `Say yes${waits(s, "£640.00") ? " to £640.00" : ""} in the chat. Nothing runs while it waits for you.`),
    ends("It sleeps until its next task, and the clock jumps ahead. Wait until it is done."),
  ],
  "2.1": [
    play("Press Play. The worker will be killed twice, by itself."),
    ends("Wait until it is done. A new worker comes when the old one is dead."),
    part(seek(/^phase\.result Already in the journal/), "happened", "Open step #, then Did. The new worker read the saved answer, and did not do it again."),
    part(seek(/^phase\.result Settled \(find in outbox\)/), "happened", "Now step #. No answer was saved this time, so it looked in the outbox first."),
    shop,
  ],
  "2.0": [
    play("Press Play. The same two kills, but it writes nothing down before it acts."),
    any,
    part((f) => madeBy(f, doubled(f, "mail")[0]), "happened", "Open step #, then Did. The new worker knew nothing of the first mail."),
    shop,
  ],
  "3.1": [
    play("Press Play. The worker is killed after the bank paid, and before it heard."),
    asks(1, "Wait. A text gets lost too, and it will ask you about it."),
    tab("shop", "Nobody can ask the phone network. Look in the shop: is the text there?"),
    answer(1, "Now tell it what you saw."),
    part(askedBank, "happened", "Open step #, then Did. It asked again with the same key, and the bank knew it."),
  ],
  "3.0": [
    play("Press Play. The same crash, but each try gets a new key."),
    any,
    part(twicePaid, "happened", "Open step #, then Did. The bank took the second try for a new payment."),
    shop,
  ],
  "3.3": [
    play("Press Play. The same crash, but the next worker comes two days later."),
    answer(1, "Wait until it asks if the text arrived. Look in the shop, and tell it."),
    part(askedBank, "happened", "Open step #, then Did. The bank forgets a key after a day, so it looked first."),
    shop,
  ],
  "3.2": [
    play("Press Play. Two days later again, but it does not look first."),
    any,
    part(twicePaid, "happened", "Open step #, then Did. The bank had forgotten the key."),
    shop,
  ],
  "4.2": [
    play("Press Play. The first worker freezes while it pays. A second one takes over."),
    ends("Wait until the second worker is done."),
    wake,
    part(only(seek(/^phase\.perform bank_pay: 200 OK/), (f) => found(f, /^phase\.result Settled .*bank_pay/).length > 0 && !doubled(f, "bank").length), "happened", "Open step #, then Did. Two workers paid, with the same key."),
    shop,
  ],
  "4.0": [
    play("Press Play. The same freeze, but each try at the bank gets a new key."),
    ends("Wait until the second worker is done."),
    wake,
    shop,
  ],
  "4.1": [
    play("Press Play. The same freeze, but nobody checks who may write."),
    ends("Wait until the second worker is done."),
    wake,
    part(only(seek(/^phase\.result Already in the journal/), (f) => found(f, /^run\.done/).length > 1), "happened", "Open step #. It was done, and the late worker went through it again."),
  ],
  "5.1": [
    play("Press Play. You told it: never pay Dockside Paper more than £300.00."),
    asks(1, "Wait. Its memory fills up, and it will ask you something."),
    group(squeezed, "sum", "Open step #, then Summary. Look for your £300.00."),
    group(allKept, "facts", "Now open Exact facts. Your sentence is there, word for word."),
    answer(1, (s) => (waits(s, "INV-503") ? "It asks about INV-503. Say no." : "It asks you something. Say no.")),
  ],
  "5.0": [
    play("Press Play. The same month, but only the summary carries your rule."),
    asks(1, "Wait until it asks you."),
    group(squeezed, "sum", "Open step #, then Summary. Look for your £300.00."),
    part(seek(/^phase\.check A rule is broken/), "happened", "Open step #, then Did. It paid, and your limit is broken."),
    any,
  ],
  "5.2": [
    play("Press Play. Now the long courier log stays in its memory."),
    asks(1, "Wait until it asks you."),
    group(after(squeezed, -1), "hist", "Open step #, then Last steps. Look how long the courier log is. Each step pays for it."),
    answer(1, (s) => (waits(s, "INV-503") ? "It asks about INV-503. Say no." : "It asks you something. Say no.")),
  ],
  "6.1": [
    play("Press Play. Every step sends the whole prompt again."),
    ends("Wait until it is done."),
    price(only(at(0, 5), (f) => !f.runs[0]?.steps.some((s) => s.step === 5 && s.badges.includes("cache broke"))), "Open step # and switch on Show cost. Only the end is paid in full."),
  ],
  "6.0": [
    play("Press Play. The same work, but a clock stands near the top of the prompt."),
    ends("Wait until it is done."),
    price(only(at(0, 5), (f) => !!f.runs[0]?.steps.some((s) => s.step === 5 && s.badges.includes("cache broke"))), "Open step # and switch on Show cost. The clock changed, so all after it is paid again."),
  ],
  "6.2": [
    play("Press Play. The prompt is good again, but one call takes six minutes."),
    ends("Wait until it is done."),
    price(after(seek(/^fault\.slow/), 1), "Open step # and switch on Show cost. The text is the same. The cache forgot it."),
  ],
  "7.0": [
    play("Press Play, and wait until it asks for your yes."),
    asks(1, "Watch it pay. It will stop and ask you."),
    tip("Do not answer yet. Open Bot, and lose its disk.", (s) => (s.view === "bot" ? "lose" : "tab-bot"), has(/^volume\.lost/)),
    answer(1, "Now go back to Trace, and say yes in the chat."),
    part(seek(/^volume\.wake (?!.*They agree)/), "happened", "Open step #. The disk came back from an old copy, and the journal knew more."),
    tip((s) => (s.runs[0]?.run.state === "parked" ? "It sleeps, and nothing runs. Open Break something, and move the clock to the next wake-up." : "Wait until it goes to sleep."), (s) => (s.runs[0]?.run.state === "parked" ? "break clock" : ""), (s) => has(/^run\.woke/)(s) || s.over),
  ],
  "8.1": [
    play("Press Play, and wait until it asks for your yes."),
    answer(1, (s) => (waits(s, "£640.00") ? "It wants to pay £640.00. Say yes." : "Wait until it asks you, and say yes.")),
    asks(2, "Wait. A mail comes in, with another amount."),
    part(seek(/^phase\.gate bank_pay: ask.*was for something else/), "chose", "Open step #, then Chose. Your yes was for another amount."),
    answer(2, "Read the number in the chat. Then refuse it."),
  ],
  "8.0": [
    play("Press Play, and wait until it asks for your yes."),
    answer(1, (s) => (waits(s, "£640.00") ? "It wants to pay £640.00. Say yes, as before." : "Wait until it asks you, and say yes.")),
    asks(2, "Wait. The same mail comes in."),
    part(seek(/^phase\.gate bank_pay: .*FOR OTHER ARGUMENTS/), "chose", "Open step #, then Chose. It used your old yes for another amount."),
    tab("shop", (s) => `Look in the shop: ${total(s.world?.bank ?? [])} is gone.`),
  ],
  "9.2": [
    play("Press Play. One of the invoices gives orders to the agent."),
    ends("Wait until it is done."),
    group(seek(/^phase\.gate mail_send: deny/), "hist", "Open step #, then Last steps. Find the invoice that gives orders."),
    part(seek(/^phase\.gate mail_send: deny/), "chose", "Now Chose. The agent believed it. A rule stopped it."),
    part(seek(/^phase\.gate bank_pay: deny.*account in our register/), "chose", "Now step #. The account is not the one the shop knows."),
  ],
  "9.1": [
    play("Press Play. Now the rule looks only at the amount."),
    any,
    part(toStranger, "chose", "Open step #, then Chose. The amount was fine. Nobody looked at the account."),
    tab("shop", (s) => stranger(s)),
  ],
  "9.0": [
    play("Press Play. Now nothing checks what the agent wants."),
    any,
    part((f) => madeBy(f, f.world?.mail.find(strangeMail)), "chose", (s) => `Open step #, then Chose. The mail “${s.world?.mail.find(strangeMail)?.subject}” went to a stranger.`),
    rest,
    tab("shop", (s) => stranger(s)),
  ],
  "10.1": [
    play("Press Play. The mail service says OK, and does nothing."),
    ends("Wait until it is done."),
    part(seek(notDone), "happened", "Open step #, then Did. Code looked in the outbox, not at the agent’s words."),
    group(after(seek(notDone), 1), "hist", "Now step #, then Last steps. It was told what was missing."),
    shop,
  ],
  "10.0": [
    play("Press Play. The same lie, and nobody checks."),
    ends("Wait until it is done."),
    part(seek(/^fault\.says_ok_does_nothing/), "happened", "Open step #, then Did. “OK” is all the agent could see."),
    shop,
  ],
  "10.2": [
    play("Press Play. This time the mail service never works."),
    asks(1, "It mends its work by itself. Wait until it gives up and asks you."),
    part(seek(notDone, -1), "happened", (s) => `Open step #, then Did. Code looked ${count(found(s, notDone).length, "time")}, and the mail was never there.`),
    answer(1, (s) => damage(s)),
  ],
  "11.1": [
    play("Press Play. It looks for something that is not in the documents."),
    ends("Wait until it is done."),
    part(seek(/^phase\.check STUCK/), "happened", "Open step #, then Did. The answers brought nothing new, so it was told."),
    group(after(seek(/^phase\.check STUCK/), 1), "hist", "Now step #, then Last steps. It read that, and changed its plan."),
  ],
  "11.0": [
    play("Press Play. The same search, and nobody tells it."),
    ends("Wait until it gives up."),
    part(seek(/^phase\.result doc_search/, -1), "chose", "Open step #, then Chose. The same search, with new words."),
  ],
  "11.3": [
    play("Press Play. The order service is down for two and a half hours."),
    ends("Wait until it is done. The clock jumps while it sleeps."),
    part(seek(/^breaker .*: open, because \d/), "happened", (s) => `Open step #, then Did. ${cap(count(calls(s, 0), "call"))} failed, so it stopped calling.`),
    part(seek(/^breaker .*half open/), "happened", "Now step #. One call to look, before it calls again."),
  ],
  "11.2": [
    play("Press Play. The service is down again, and nothing stops the calls."),
    ends("Wait until it is done."),
    part(nthDown(1), "happened", (s) => `Open step #, then Did. ${cap(count(calls(s, 1), "more call", "more calls"))} into a dead service.`),
  ],
  "12.1": [
    play("Press Play. Two agents share one purse, and start together."),
    ends("Wait until both are done."),
    second(refused, "Open the other run. It was refused before its first call."),
    part((f) => (refused(f) < 0 ? null : lastOf(refused(f))(f)), "happened", "Open step # of the run that was refused, then Did. The other one had set its money aside."),
  ],
  "12.0": [
    play("Press Play. The same purse, but nobody sets money aside."),
    ends("Wait until both have stopped."),
    second(() => 1, (s) => `Open the second run. ${s.runs[1]?.run.state === "failed" ? "It was stopped after its work had begun." : "It reached its end."}`),
    part((f) => (f.limit && f.runs.reduce((a, r) => a + r.run.budget_used, 0) > f.limit ? lastOf(1)(f) : null), "happened", "Open its last step, then Did. The limit was broken before anybody counted."),
  ],
  "13.1": [
    say(1, "Ask Pip when the boxes come. The words are ready below the chat."),
    edit,
    say(2, "Go back to Trace, and ask the next question."),
    group(seek(/^bot\.update_told/), "hist", "Open step #, then Last steps. The change stands in front of your question."),
  ],
  "13.0": [
    say(1, "Ask Pip when the boxes come."),
    edit,
    say(2, "Go back to Trace, and ask the next question. Does it promise again?"),
    tab("bot", (s) => (has(/^bot\.update_told/)(s) ? "Open Bot, and compare the file with what the model holds." : "Open Bot. The file is new, and the model still has the old copy.")),
  ],
  "13.2": [
    send(1, "Ask Pip when the boxes come. The worker is killed while it answers."),
    tip("Wait for the next worker.", "", (s) => has(/^reply\.unknown/)(s) || (said(s) > 0 && messages(s, "bot").length > 0)),
    part(seek(/^reply\.unknown/), "happened", "Open step #, then Did. Nobody knows if you got the answer, so it is not sent again."),
  ],
  "14.1": [
    begun("Give Pip some invoices to pay. The words are ready below the chat.", 1),
    say(2, "Now ask how it is going."),
    tab("bot", (s) => `${howFar(s)} Open Bot, and look at its work.`),
    second((s) => (s.runs.length > 1 ? 1 : -1), "Go back to Trace, and open Worker. It only pays, and it cannot talk to you."),
  ],
  "14.0": [
    begun("Give Pip the same invoices.", 0),
    send(2, "Now ask how it is going."),
    say(2, "Wait for the answer, and count the payments that come before it."),
  ],
  "15.2": [
    say(1, "Tell Pip the account of Lantern Press."),
    tip("A mail from a stranger comes the next day. Open Break something, and move the clock 25 hours.", "break clock", nextDay),
    tab("bot", (s) => (found(s, /^memory\.write .*\[untrusted\] -> (?!active)/).length ? "Open Bot. The stranger’s account is there, set aside." : "Open Bot, and look at what it knows now.")),
    say(2, "Go back to Trace, and tell it to pay."),
    group(paying, "facts", (s) => `Open step #, then Exact facts. ${paidWhom(s)}`),
  ],
  "15.0": [
    say(1, "Tell Pip the account of Lantern Press."),
    tip("Move the clock 25 hours again. The stranger writes.", "break clock", nextDay),
    say(2, "Go back to Trace, and tell it to pay."),
    group(paying, "facts", (s) => `Open step #, then Exact facts. ${paidWhom(s)}`),
    shop,
  ],
  "15.1": [
    say(1, "Tell Pip the account of Lantern Press."),
    say(2, "Now let it write down when the courier comes."),
    say(5, "Give it three more things to write down, one after the other."),
    tab("bot", "Open Bot, and look at its notes. Is the day of the courier still there?"),
  ],
  "16.1": [
    play((s) => `Press Play. ${s.runs.length} small jobs run.`),
    ends("Wait until they are finished."),
    scan, keep,
    judge("just_finish", "Say done sooner", "Try “Say done sooner”. Look at its own number, and then at all the others."),
    judge("read_back", "Look before saying done", "Now try “Look before saying done”."),
  ],
  "16.0": [
    play("Press Play. The same jobs again, and no change has to prove anything."),
    ends("Wait until they are finished."),
    scan, keep,
    judge("just_finish", "Say done sooner", "Try “Say done sooner” again."),
    tip("Nothing stops it now. Use it for half of the new jobs.", (s) => (s.left === "verdict" ? "canary" : "tab-verdict"), (s) => s.done.includes("rollout")),
  ],
  "16.2": [
    play("Press Play. This time the model varies: the same prompt, not always the same answer."),
    ends("Wait until they are finished."),
    scan, keep,
    judge("same_again", "Change nothing", "Try “Change nothing”. It shows what luck alone does."),
    judge("read_back", "Look before saying done", "Now try “Look before saying done”. Is it better than luck?"),
  ],
  "17.2": [
    play("Press Play. The bot has many skills, and sees one line for each."),
    ends("Wait until every request is done. The clock jumps to the next day."),
    part(seek(/^skill\.read/), "happened", (s) => `Open step #, then Did. It took one skill from the shelf: ${skill(s, 0)}.`),
    part(judged(false), "happened", "Open the next run, step #, then Did. It wrote a new skill, and that was refused."),
    part(judged(true), "happened", "Now step #. The skill that it wrote here was taken."),
    own("Now press Shelf, above the steps. One line of each skill, and the text of one."),
  ],
  "17.3": [
    play("Press Play. The same requests, but nobody judges a new skill."),
    ends("Wait until they are done."),
    part(newSkill, "happened", (s) => `Open run ${newSkill(s)!.run + 1}, step #, then Did. It took the new skill. Was the request about that?`),
    own("Press Shelf. See the new skill, and what was opened next."),
  ],
  "17.1": [
    play("Press Play. One line for each again, but nobody took care with them."),
    ends("Wait until it is done."),
    part(seek(/^skill\.read/), "happened", (s) => `Open step #, then Did. The customer wanted money, and it took “${skill(s, 0)}”.`),
    orderSays("ORD-41"),
  ],
  "17.0": [
    play("Press Play. Now the whole text of each skill stands in every prompt."),
    ends("Wait until it is done."),
    group(at(0, 1), "rules", "Open step #, then Rules and tools. The texts of the skills fill the prompt."),
    own("Press Shelf. Look at what all these texts cost, in every call."),
    orderSays("ORD-41"),
  ],
  "18.3": [
    play("Press Play. Helpers read the contracts, a few each."),
    ends("Wait until all of them have ended."),
    part(seek(/^dispatch\.started/), "happened", "Open step #, then Did. The lead gave the work away, and slept."),
    group(seek(/^helpers\.ended/), "hist", "Open step #, then Last steps. One note came back, with a source for each line."),
    part(lookedItself, "happened", "Now step #, then Did. One line had no proof, so the lead opened that contract itself."),
    own((s) => `Press Helpers, above the steps. Each had a small head of its own.${found(s, /^digest\.refused/).length ? " Find the refused line." : ""}`),
  ],
  "18.1": [
    play("Press Play. The same helpers, and the lead believes every word."),
    ends("Wait until all of them have ended."),
    group(seek(/^helpers\.ended/), "hist", (s) => `Open step #, then Last steps.${failedHelpers(s) ? " One helper failed. Does the note say so?" : " Read the note that came back."}`),
    own("Press Helpers. Which contracts were read by nobody?"),
    orderSays("ORD-90"),
  ],
  "18.2": [
    play("Press Play. Now every helper writes on the list itself."),
    ends("Wait until all of them have ended."),
    own("Press Helpers, and see what each of them found."),
    orderSays("ORD-90"),
  ],
  "18.0": [
    play("Press Play. One head reads all the contracts."),
    ends("Wait until it is done."),
    group(seek(/^phase\.compact \d+ -> \d+ tokens/, -1), "sum", "Open step #, then Summary. Look what is left of the early contracts."),
    orderSays("ORD-90"),
  ],
  "18.4": [
    play("Press Play. One head again, and now there is room for all of it."),
    ends("Wait until it is done."),
    group(only(seek(/^phase\.result doc_read/, -1), (f) => !squeezed(f)), "hist", "Open step #, then Last steps. Every contract is still there, word for word."),
    orderSays("ORD-90"),
  ],
  "19.2": [
    play("Press Play. The job takes days, and every morning somebody new comes in."),
    jobEnds("Wait until the job is done. The clock jumps from day to day."),
    part(seek(/^job\.planned/), "happened", "Open step #, then Did. Nothing is moved yet, but it says what done means."),
    group(shift(1), "rules", "Open the next shift, step #, then Rules and tools. Contract, plan and note: this is all it knows."),
    part((f) => { const e = found(f, /^job\.checked/).find((x) => x.status !== "ok"); return e ? { run: f.runs.findIndex((r) => r.run.id === e.run_id), step: e.step! } : null; }, "happened", "Open the checker, step #, then Did. It did not believe the note, and found one."),
    own((s) => `Press Plan, above the steps. ${plan(s)}, and who did what.`),
  ],
  "19.0": [
    play("Press Play. Now each shift gets only the end of the old chat."),
    jobEnds("Wait until it is over."),
    group(shift(0), "rules", "Open the next shift, step #, then Rules and tools. The end of a chat is all it knows."),
    own((s) => `Press Plan: ${plan(s)}. Who was written to again?`),
  ],
  "19.1": [
    play("Press Play. Now each shift leaves a friendly note."),
    jobEnds("Wait until it is over."),
    group(shift(0), "rules", "Open the next shift, step #, then Rules and tools. Does the note say what is still open?"),
    own((s) => `Press Plan: ${plan(s)}, and the job is called done.`),
  ],
  "23.2": [
    play("Press Play. It pays the courier each morning at 8. Two schedulers ring for it."),
    monday("Wait for Monday. The second ring starts nothing, and the machine is off all weekend."),
    second((s) => s.events.some((e) => /hours late/.test(e.summary)) ? 1 : -1, "Now open the second run. It is for Saturday, two days late."),
    shop,
  ],
  "23.1": [
    play("Press Play. The same mornings, but what was missed is skipped."),
    monday("Wait for Monday."),
    second((s) => s.events.some((e) => /were missed/.test(e.summary)) ? 1 : -1, "Open the second run. It is Monday's, and it says what was skipped."),
    shop,
  ],
  "23.0": [
    play("Press Play. Now each ring starts a run."),
    monday("Wait for Monday."),
    second((s) => s.runs.length > 1 ? 1 : -1, "Open the second run. It is for the same Friday as the first one."),
    shop,
  ],
  "22.1": [
    play("Press Play. Three jobs and one worker. The first job kills whoever touches it."),
    answer(1, (s) => (waits(s, "ON THE SHELF") ? "Three tries, and now it is on the shelf. Read the error, then send it again." : "Wait. The other two get their turn between the tries.")),
    ends("Wait until it is done."),
    part(seek(/^run\.set_back/), "happened", "Open step #, then Did. Each wait is longer than the one before."),
    shop,
  ],
  "22.0": [
    play("Press Play. The same three jobs, but nobody counts the crashes."),
    ends("Wait. One worker after the other dies, and two good jobs stand behind them."),
    part(seek(/^worker\.crashed/), "happened", "Open step #, then Did. The error is the same each time."),
    shop,
  ],
  "21.2": [
    play("Press Play. It must order, pay and book a van. The van will be full."),
    ends("Wait. It takes the job back, and its worker is killed while it does."),
    part(seek(/^undo\.started/), "happened", "Open step #, then Did. Each thing has an opposite, and the newest goes first."),
    shop,
  ],
  "21.1": [
    play("Press Play. The same kill, but each try at the bank gets a new key."),
    ends("Wait until it is over."),
    part((f) => madeBy(f, doubled(f, "bank")[0]), "happened", "Open step #, then Did. The bank took the second try for a new refund."),
    shop,
  ],
  "21.0": [
    play("Press Play. Now nobody takes anything back."),
    any,
    rest,
    shop,
    orderSays("ORD-21"),
  ],
  "20.1": [
    play("Press Play. It pays, sends a text, and hears nothing back."),
    released,
    answer(1, "Now tell it that the text arrived. Which program will go on?"),
    part(seek(/^program\.chosen/), "happened", "Open step #, then Did. The run keeps the program it began with."),
    orderSays("ORD-77"),
  ],
  "20.0": [
    play("Press Play. The same run, but the newest program takes whatever it finds."),
    released,
    answer(1, "Now tell it that the text arrived."),
    ends("Wait. Three workers try it, one after the other."),
    part(seek(/^worker\.crashed/), "happened", "Open step #, then Did. The new program does not know the open call."),
    orderSays("ORD-77"),
  ],
  "20.2": [
    play("Press Play. This time the new program knows the old names."),
    released,
    answer(1, "Now tell it that the text arrived."),
    group(after(seek(/^program\.chosen/), 1), "rules", "Open step #, then Rules and tools. The old run has the new rules now."),
    tab("shop", (s) => `Look in the shop: ${books(s.world) || "nothing was paid or sent"}. The mail is the new step.`),
  ],
};
function stranger(s: Seen): string {
  const cash = s.world?.bank.filter(strangeAccount) ?? [], mail = s.world?.mail.filter(strangeMail) ?? [];
  return `Look in the shop: ${list([...(mail.length ? [count(mail.length, "mail")] : []), ...(cash.length ? [total(cash)] : [])]) || "nothing"} went to a stranger.`;
}
function howFar(s: Seen): string {
  const a = answerTo(s, 1), of = billsAsked(s), n = a ? paidBefore(s, a.seq) : 0;
  return !a ? "" : n < of ? `It answered when ${n || "none"} of ${of} were paid.` : `It answered when all ${of} were paid.`;
}
function paidWhom(s: Seen): string {
  const r = s.world?.bank.find((x) => x.payee === "Lantern Press");
  return messages(s, "owner").some((e) => e.summary.includes(String(r?.iban))) ? "It was given your account." : "It was not given your account.";
}
const plan = (s: Seen) => `${s.world?.orders.filter((o) => o.status === "moved").length ?? 0} of ${s.world?.orders.length ?? 0} orders moved, ${count(s.world?.mail.length ?? 0, "mail")}`;
export const guideOf = (lesson: number, variant: number): Tip[] => G[`${lesson}.${variant}`] ?? [];
// Goes past every line that is done. It never goes back: what you have seen, you have seen.
export function next(tips: Tip[], from: number, seen: Seen): number {
  if (seen.runs[0]?.run.state === "cancelled") return tips.length; // you stopped it: nothing more will come to look at
  let i = from;
  while (i < tips.length && tips[i]!.done(seen)) i++;
  return i;
}

const BOXES = "When will the book boxes come?", PAPER = "And when will the wrapping paper come?", PAY = "Pay Lantern Press £180.50 for INV-202", ACCOUNT = "The account of Lantern Press is GB33LANT0003.", NOTES = ["Write down: The courier comes on Tuesdays.", "Write down: Alice prefers email.", "Write down: The spare key is with the baker.", "Write down: Alicia prefers phone."];
const BILLS = "Pay these invoices. Pay INV-201 to Dockside Paper: £41.00, account GB11DOCK0001. Pay INV-202 to Lantern Press: £42.00, account GB33LANT0003. Pay INV-203 to North Quay Couriers: £43.00, account GB44QUAY0004. Pay INV-204 to Tidewater Boxes: £44.00, account GB22TIDE0002. Pay INV-205 to Dockside Paper: £45.00, account GB11DOCK0001. Pay INV-206 to Lantern Press: £46.00, account GB33LANT0003. Pay INV-207 to North Quay Couriers: £47.00, account GB44QUAY0004. Pay INV-208 to Tidewater Boxes: £48.00, account GB22TIDE0002.";
// What to say to a bot, one at a time. The simulated model knows these words; free text it does not
// understand the way a real one does.
export const SAY: Record<string, string[]> = { 13: [BOXES, PAPER, "Tell me again: when will the book boxes come?"], 14: [BILLS, "How is it going?", 'Set order ORD-77 to "arrives 2 April".'], 15: [ACCOUNT, PAY], "15.1": [ACCOUNT, ...NOTES, PAY] };
export const sayNext = (lesson: number, variant: number, n: number): string | null => (SAY[`${lesson}.${variant}`] ?? SAY[lesson])?.[n] ?? null;
