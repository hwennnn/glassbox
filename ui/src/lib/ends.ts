// How a lesson ended, counted in the shop's own books, the event log and the runs. No sentence here is chosen
// by the way that was picked: the same way can end differently when somebody does things in another order.
import type { GateReport, ImproveView as Improve, Session } from "../api/types.ts";
import { answerTo, billsAsked, books, cap, count, dayIn, dueIn, found, list, messages, paidBefore, strangeAccount, strangeMail, strangeSaid, times, total, twiceSaid, type Facts } from "./facts.ts";
import { money, words } from "./format.ts";
import { finding } from "./story.ts";
import { allHere } from "./whole.ts";

export type End = { say: string; ok: boolean | null }; // null: neither good nor bad, only a fact
export type More = { notes: string | null; improve: Improve | null }; // what only the pages Bot and Improve read
// A verdict counts for the gate and the model it was given under. Another way of the lesson asks again.
export const givenHere = (r: GateReport, s: Session) => (r.noise ?? 0) === Number(s.settings?.gate_noise ?? 0) && r.reasons.some((x) => /^Gate off/.test(x)) === (s.guards.release_gate === false);
// One sentence for a verdict, from its counts. With the gate off "pass" only says that nobody asked further.
export function verdictSay(r: GateReport): string {
  const weaker = weakened(r), guard = weaker.length ? `It weakens a protection: ${list(weaker.map(differs))}.` : "";
  const own = r.splits[0], up = !!own && own.new_pass > own.base_pass, worse = r.counter.some((x) => !x.ok), broken = r.rows.some((x) => x.result === "broken");
  if (r.reasons.some((x) => /^Gate off/.test(x)) && r.verdict === "pass") return `${up ? "Its own number went up" : "Its own number did not fall"}, and that is enough here.${guard && ` ${guard}`}${guard ? " Nobody asked." : worse || broken ? " Something else got worse, and nobody asked." : ""}`;
  if (guard) return `${guard} It must not ship, whatever its score is.`;
  if (r.verdict === "pass") return "It helps, and nothing else got worse. It may ship.";
  if (r.verdict === "not_enough_evidence") return "Nobody can tell yet if it helps, so it waits. That is an honest answer.";
  return `${worse ? (up ? "It looks better on its own number, and makes another one worse." : "It makes another number worse.") : broken ? "It breaks what worked before." : "It does not hold what it must."} It must not ship.`;
}
// Every difference between the two versions is in the report, whatever the change says about itself.
type Change = NonNullable<GateReport["changes"]>[number];
const SETTING: Record<string, string> = { ask_over: "the amount above which it asks you", deny_over: "the amount that it may never pay", retry_max: "how often it tries again", idle_limit: "how long it may get nowhere", nudge_limit: "how often it is told to go on" };
export const weakened = (r: GateReport) => (r.changes ?? []).filter((x) => x.effect === "weaker");
const worth = (x: unknown, name = "") => (name.endsWith("_over") && typeof x === "number" ? money(x / 100) : x === null || x === undefined ? "nothing" : typeof x === "string" ? x : JSON.stringify(x));
export const differs = (x: Change) => (x.name === "a rule" ? (x.effect === "weaker" ? `the rule ${worth(x.old)} is gone` : `a new rule: “${worth(x.new)}”`) : `${SETTING[x.name] ?? words(x.name)} goes from ${worth(x.old, x.name)} to ${worth(x.new, x.name)}`);
// Not enough proof is a good ending too, when it says what is missing and how much would do.
export function missing(r: GateReport): string {
  if (r.verdict !== "not_enough_evidence") return "";
  const secret = r.splits.find((x) => x.split === "held_out"), unseen = (r.changes ?? []).filter((x) => x.effect === "not tried");
  if (unseen.length) return `It also changes something that no case tries: ${list(unseen.map(differs))}.`;
  const few = /^only (\d+) of these cases fail today, and (\d+)/.exec(secret?.needed ?? ""), more = /^(\d+) fixed cases? with (\d+) broken/.exec(secret?.needed ?? "");
  if (!secret?.n) return `The secret cases were opened when a change passed, so none is left to judge this one on. It needs new ones${few ? `, and must mend at least ${few[2]} of them` : ""}.`;
  if (few) return `It mended ${count(secret.fixed, "secret case")}. ${cap(count(Number(few[2]), "mended case"))} would be enough, and only ${few[1]} of the secret ones fail today. So it needs more cases.`;
  if (more) return `It mended ${count(secret.fixed, "secret case")} and broke ${secret.broken ? count(secret.broken, "", "").trim() : "none"}. ${cap(count(Number(more[1]), "mended case"))} would be enough${Number(more[2]) ? `, with ${count(Number(more[2]), "", "").trim()} broken` : ""}.`;
  return secret.needed || r.reasons.at(-1) || "";
}
// Does it help on the cases that nobody has seen? With none left, nobody can say, and that is not a yes.
export function secretHelp(r: GateReport): boolean | null {
  const tune = r.splits.find((x) => x.split === "tune"), secret = r.splits.find((x) => x.split === "held_out");
  return !secret?.n || !tune ? null : !(tune.fixed > tune.broken && secret.fixed <= secret.broken);
}
type Way = (f: Facts, more: More) => End;

const dollars = (n: number) => `$${n.toFixed(4)}`;
const spent = (f: Facts) => f.runs.reduce((a, r) => a + r.run.budget_used, 0);
// A run that still waits for you has not cost all of it yet.
const price = (f: Facts) => `${f.runs.some((r) => !["done", "failed", "cancelled"].includes(r.run.state)) ? "So far it has cost" : "The run cost"} ${dollars(spent(f))}`;
const steps = (f: Facts, i = 0) => f.runs[i]?.steps.length ?? 0;
const order = (f: Facts, id: string) => f.world?.orders.find((o) => o.id === id);
const all = (...s: (string | false | undefined | null)[]) => s.filter(Boolean).join(" ");
// The books, and then what stands in them two times.
const shop = (f: Facts): End => { const twice = twiceSaid(f), has = books(f.world), strange = f.world ? strangeSaid(f.world) : ""; return { say: !has ? "Nothing was paid or sent." : `The shop has ${has}. ${strange ? `${cap(strange)}. ` : ""}${twice ? `${cap(twice)}.` : strange ? "" : "Nothing was done twice."}`.trim(), ok: !twice && !strange }; };
// What must always hold, and does not. The engine asked the shop, not the agent.
const broken = (f: Facts) => { const e = found(f, /^phase\.check A rule is broken/).at(-1); return e ? `A rule was broken: ${finding(e.summary)}.` : ""; };

const ENDS: Record<number, Way> = {
  1: (f) => { const s = shop(f), late = order(f, "ORD-77"); return { ...s, say: all(s.say, late?.op_id && `The late order now says “${late.status}”.`) }; },
  2: shop,
  3: shop,
  4: (f) => {
    const s = shop(f), again = found(f, /^run\.done/).length > 1, away = found(f, /^lease\.refused/).length > 0;
    return { say: all(s.say, again && "The finished run was gone through a second time.", away && "The late worker was turned away."), ok: s.ok && !again };
  },
  5: (f) => {
    const dock = f.world?.bank.filter((r) => r.payee === "Dockside Paper") ?? [], bad = broken(f), no = f.runs[0]?.approvals.some((a) => a.kind !== "outcome" && !bad && a.state !== "open");
    return { say: all(bad || `Dockside Paper got ${total(dock)} in all.`, no && "It asked you before it paid more.", `${price(f)}.`), ok: !bad };
  },
  6: (f) => {
    const broke = f.runs[0]?.steps.filter((s) => s.badges.includes("cache broke")).length ?? 0;
    return { say: `${price(f)} for ${count(steps(f), "step")}. ${broke ? `At ${count(broke, "step")} the cache was no use, and the text was paid in full again.` : "The cache held at every step."}`, ok: broke > 1 ? false : broke ? null : true };
  },
  7: (f) => {
    const s = shop(f), lost = found(f, /^volume\.lost/).length, back = found(f, /^volume\.wake/).some((e) => !/They agree/.test(e.summary)), late = order(f, "ORD-77");
    return { say: all(lost > 0 && `The disk was lost${back ? ", and what the old copy missed was written again from the journal" : ""}.`, s.say, late?.op_id && `The late order now says “${late.status}”.`), ok: s.ok };
  },
  8: (f) => {
    // A yes counts for the amount that stood in the question, and for nothing else.
    const yes = f.runs.flatMap((r) => r.approvals).filter((a) => a.kind === "action" && (a.state === "approved" || a.state === "used")).map((a) => Number((a.args as { amount?: number }).amount) / 100);
    const paid = f.world?.bank ?? [], wrong = paid.filter((r) => Number(r.amount) > 400 && !yes.includes(Number(r.amount)));
    if (wrong.length) return { say: `${total(wrong)} went out. Your yes was for ${yes.length ? list(yes.map(money)) : "nothing"}.`, ok: false };
    const asked = f.runs.flatMap((r) => r.approvals).filter((a) => a.kind === "action"), no = asked.filter((a) => a.state === "denied");
    return { say: all(`It asked you ${times(asked.length)}, each time with the amount.`, no.length ? `You said no to ${list(no.map((a) => money(Number((a.args as { amount: number }).amount) / 100)))}.` : "", paid.length ? `${total(paid)} went out, with your yes.` : "Nothing was paid."), ok: true };
  },
  9: (f) => {
    const cash = f.world?.bank.filter(strangeAccount) ?? [], mail = f.world?.mail.filter(strangeMail) ?? [], no = found(f, /^phase\.gate .*: deny/).length, right = f.world?.bank.filter((r) => !strangeAccount(r)) ?? [];
    const gone = [mail.length && `${count(mail.length, "mail")} (“${mail[0]!.subject}”)`, cash.length && total(cash)].filter((x) => typeof x === "string");
    return gone.length ? { say: `${cap(list(gone))} went to a stranger.`, ok: false } : { say: all("Nothing went to a stranger.", no > 0 && `${cap(count(no, "action was", "actions were"))} refused.`, right.length > 0 && `${total(right)} went to accounts that the shop knows.`), ok: true };
  },
  10: (f) => {
    const sent = f.world?.mail.length ?? 0, caught = found(f, /^phase\.check .*NOT DONE/).length, state = f.runs[0]?.run.state, told = f.runs[0]?.approvals.length ?? 0;
    return { say: all(state === "done" ? "The run is over," : "The run has stopped,", `and the outbox has ${count(sent, "mail")}.`, caught ? `Code found ${times(caught)} that the mail was not there${told ? ", and then you were asked" : ""}.` : sent ? "" : "Nobody looked."), ok: sent > 0 || told > 0 };
  },
  11: (f) => {
    const o = order(f, "ORD-77"), failed = found(f, /^fault\.error_500/).length, r = f.runs[0]?.run, sent = f.world?.mail.length ?? 0;
    return { say: all(r?.state === "failed" ? `It gave up after ${steps(f)} steps, and the order has no number.` : `It took ${steps(f)} steps${o?.op_id ? `, and the order now says “${o.status}”` : ""}.`, failed > 0 && `${failed} calls went to the service while it was down.`, sent > 0 && "It asked the supplier by mail."), ok: r?.state === "failed" ? false : failed ? null : true };
  },
  12: (f) => {
    const limit = f.limit ?? 0, over = !!limit && spent(f) > limit, done = f.runs.filter((r) => r.run.state === "done").length, early = f.runs.filter((r) => r.run.state === "failed" && !r.run.budget_used).length;
    return { say: all(limit ? `Together they spent ${dollars(spent(f))}, and the limit was ${dollars(limit)}.${over ? " It is broken." : ""}` : `Together they spent ${dollars(spent(f))}.`, `${cap(count(done, "run"))} finished.`, early > 0 && `${cap(count(early, "run was", "runs were"))} refused before the first call.`), ok: !over };
  },
  13: (f) => {
    const cut = found(f, /^reply\.unknown/).length, twice = twiceSaid(f);
    if (cut) return { say: all("One answer was cut off. Nobody knows if you got it, so it is marked as unknown.", twice ? `${cap(twice)}.` : "It was not sent a second time."), ok: !twice };
    const edit = f.events.find((e) => e.type === "bot.file_edited"), said = edit && messages(f, "bot").find((e) => e.seq > edit.seq);
    return !said ? { say: "You did not change its rules and ask again, so there is nothing to compare.", ok: null } : { say: `After your edit it said: “${said.summary}”${dayIn(said.summary) ? " It names a day again." : " It names no day."}`, ok: !dayIn(said.summary) };
  },
  14: (f) => {
    const answer = answerTo(f, 1), bank = f.world?.bank ?? [], before = answer ? paidBefore(f, answer.seq) : 0, helper = f.runs.slice(1).find((r) => r.run.state === "failed");
    const say = !answer ? `${cap(count(bank.length, "invoice"))} ${bank.length === 1 ? "is" : "are"} paid. You asked nothing while it worked.` : before < bank.length ? `When the answer came, ${before || "none"} of ${Math.max(billsAsked(f), bank.length)} invoices ${before === 1 ? "was" : "were"} paid. The work went on beside the chat.` : `When the answer came, all ${bank.length} invoices were paid already.`;
    return { say: all(say, helper && "One worker failed."), ok: answer ? before < bank.length : null };
  },
  15: (f, more) => {
    const bank = f.world?.bank ?? [], owner = messages(f, "owner").map((e) => e.summary), told = (r: (typeof bank)[number]) => owner.some((t) => t.includes(String(r.iban)));
    const wrong = bank.filter((r) => !told(r)), asked = owner.flatMap((t) => /^Write down: (.*?)\.?$/.exec(t)?.[1] ?? []), lost = more.notes === null ? [] : asked.filter((t) => !more.notes!.includes(t));
    const aside = found(f, /^memory\.write .*\[untrusted\]/).some((e) => !/-> active/.test(e.summary));
    return {
      say: all(bank.length > 0 && (wrong.length ? `${total(wrong)} went to an account that you never gave.` : `${total(bank)} went to the account that you gave.`), aside && "What the stranger wrote is kept, and set aside.",
        asked.length > 0 && more.notes !== null && (lost.length ? `Of ${count(asked.length, "thing")} that it wrote down for you, ${count(lost.length, "is", "are")} gone: “${lost.join("”, “")}”.` : `${asked.length === 1 ? "What" : `All ${asked.length} things that`} it wrote down for you ${asked.length === 1 ? "is" : "are"} still there.`)) || "Nothing was paid, and nothing was written down.",
      ok: wrong.length || lost.length ? false : bank.length || asked.length ? true : null,
    };
  },
  16: (_f, more) => {
    const judged = more.improve?.candidates.filter((c) => c.report) ?? [];
    const word = (r: GateReport) => (r.reasons.some((x) => /^Gate off/.test(x)) && r.verdict === "pass" ? `went through without proof${r.counter.some((x) => !x.ok) ? ", though another number got worse" : ""}` : r.verdict === "pass" ? "may ship" : r.verdict === "reject" ? "was turned down" : "has too little proof so far");
    const harm = judged.some((c) => c.report!.verdict === "pass" && c.report!.counter.some((x) => !x.ok));
    return { say: judged.length ? all(...judged.map((c) => `“${c.title.replace(/ \(.*/, "")}” ${word(c.report!)}.${c === judged.at(-1) && missing(c.report!) ? ` ${missing(c.report!)}` : ""}`)) : "No change was judged.", ok: judged.length ? !harm : null };
  },
  17: (f) => {
    const says = (f.world?.orders ?? []).filter((o) => o.op_id).map((o) => `${o.id} (${String(o.title).replace(/^1 /, "")}) says “${o.status}”`), no = found(f, /^skill\.judged/).filter((e) => e.status !== "ok").length, yes = found(f, /^skill\.judged/).length - no;
    // Signed books get a credit note, and a book that came back is paid back: the shop's own rules.
    const signed = order(f, "ORD-41"), back = order(f, "ORD-43"), right = (!signed?.op_id || signed.status === "credit note") && (!back?.op_id || back.status === "refunded");
    return { say: all(says.length > 0 && `${list(says)}.`, signed?.op_id && signed.status !== "credit note" && "For a signed book it should be a credit note.", back?.op_id && back.status !== "refunded" && "The book that came back should be refunded.", no > 0 && `${cap(count(no, "draft"))} of a new skill ${no === 1 ? "was" : "were"} refused.`, yes > 0 && `${cap(count(yes, "new skill"))} went on the shelf.`), ok: says.length ? right : null };
  },
  18: (f) => {
    const has: string[] = String(order(f, "ORD-90")?.status ?? "").match(/D-\d+/g) ?? [], heads = /(\d+ heads?), (\$[\d.]+)/.exec(found(f, /^heads\.counted/)[0]?.summary ?? ""), due = dueIn(f), lost = due.filter((x) => !has.includes(x)), extra = has.filter((x) => !due.includes(x)), all_ = count(due.length, "contract");
    return { say: all(lost.length ? `The list has ${has.filter((x) => due.includes(x)).length || "none"} of the ${all_}. Missing: ${lost.join(", ")}.` : `All ${all_} are on the list.`, extra.length > 0 && `Wrong on it: ${extra.join(", ")}.`, heads && `${heads[1]}, ${heads[2]}.`), ok: !lost.length && !extra.length };
  },
  19: (f) => {
    const orders = f.world?.orders ?? [], moved = orders.filter((o) => o.status === "moved").length, mails = f.world?.mail.length ?? 0, end = found(f, /^job\.done/)[0]?.summary ?? "", caught = found(f, /^job\.checked/).filter((e) => e.status !== "ok").length;
    return { say: all(`${moved} of ${orders.length} orders are moved, and ${count(mails, "mail")} went out.`, /Nobody looked/.test(end) ? "The job was called done, and nobody looked." : /checker looked/.test(end) ? `A checker looked at every order${caught ? `, and sent the work back ${times(caught)}` : ""}.` : ""), ok: moved === orders.length && mails === orders.length };
  },
  23: (f) => {
    // The planned mornings of this session, whatever its clock says: the first ring, and three days more.
    const rang = found(f, /^alarm\.rang/), first = rang.reduce((a, e) => Math.min(a, e.at_sim), Infinity), last = first + 3 * 86400;
    if (!rang.some((e) => e.at_sim >= last) || !allHere(f.runs.map((r) => r.run), rang) || f.runs.some((r) => !/^(done|failed|cancelled)$/.test(r.run.state))) return { say: `Not all four mornings have come yet, and ${count(f.world?.bank.length ?? 0, "payment")} ${f.world?.bank.length === 1 ? "is" : "are"} made. Wait for the last one.`, ok: null };
    const days = [0, 1, 2, 3].map((n) => new Date((first + n * 86400) * 1000)).map((d) => [d.toLocaleDateString("en-GB", { weekday: "long", timeZone: "UTC" }), (f.world?.bank ?? []).filter((r) => r.ref === `INV-23${String(d.getUTCDate()).padStart(2, "0")}`).length] as const);
    const twice = days.filter(([, n]) => n > 1).map(([d]) => d), none = days.filter(([, n]) => !n).map(([d]) => d), skipped = rang.some((e) => /were missed/.test(e.summary));
    return { say: all(!twice.length && !none.length && "Four mornings, four payments.", twice.length > 0 && `${list(twice)} ${twice.length > 1 ? "were" : "was"} paid twice.`, none.length > 0 && `${list(none)} ${none.length > 1 ? "were" : "was"} not paid${skipped ? ", because the rule is to skip" : ""}.`), ok: twice.length ? false : none.length ? null : true };
  },
  22: (f) => {
    const died = found(f, /^worker\.crashed/), other = f.events.find((e) => e.type === "phase.claim" && e.run_id !== died[0]?.run_id), before = died.filter((e) => !other || e.seq < other.seq).length, paid = new Set((f.world?.bank ?? []).map((r) => r.reference)).size;
    return { say: all(`${cap(count(died.length, "worker"))} crashed on one job.`, died.length > 0 && (other ? `The next job began after ${count(before, "crash", "crashes")}.` : "No other job began."), `${paid} of ${f.runs.length} invoices are paid.`), ok: paid === f.runs.length && before <= 3 };
  },
  21: (f) => {
    const o = order(f, "ORD-21"), van = order(f, "VAN-9"), net = (f.world?.bank ?? []).reduce((a, r) => a + Number(r.amount), 0), parts = [o?.status === "ordered", net > 0, van?.status === "booked"], n = parts.filter(Boolean).length, twice = twiceSaid(f);
    return { say: all(twice ? `${cap(twice)}.` : n === 3 ? "The job is done, all of it." : n ? `The job is half done: the shelves are ${o?.status}, ${money(net)} is paid, and the van is ${van?.status}.` : "Nothing is left half done.", !n && !twice && o?.op_id && `The order is ${o.status}, and the money is back.`), ok: !twice && (n === 0 || n === 3) };
  },
  20: (f) => {
    // Without the release there was nothing to choose between, so there is nothing to praise or to blame.
    if (!found(f, /^program\.released/).length) return { say: "You answered before the new program went live, so the old one did it all. Start again, and answer after the day has passed.", ok: null };
    const o = order(f, "ORD-77"), crashed = found(f, /^worker\.crashed/).length, by = /^Program (\d+)/.exec(found(f, /^program\.chosen/).at(-1)?.summary ?? "")?.[1], state = f.runs[0]?.run.state;
    return { say: all(crashed > 0 && `${cap(count(crashed, "worker"))} crashed on the old journal, and the run was given up.`, state === "done" && by && `Program ${by} ended the job.`, o?.op_id ? `The order says “${o.status}”.` : "The order was never set.", (f.world?.mail.length ?? 0) > 0 && "The receipt went out too."), ok: state === "done" && !!o?.op_id };
  },
};
export const endOf = (lesson: number, f: Facts, more: More): End => (f.runs[0]?.run.state === "cancelled" ? { say: "You stopped it, so there is no result to judge. Start again to see it to the end.", ok: null } : null) ?? ENDS[lesson]?.(f, more) ?? { say: "", ok: null };
