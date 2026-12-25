// The guide of every lesson: a few lines, each "do this now", each with a condition that the app can check.
// The order of the variants is ours: first with the protection on, so that you see it work, then without.
import type { Approval, LabEvent, RunDetail } from "../api/types.ts";
import type { Part } from "./story.ts";

export type Seen = {
  events: LabEvent[]; runs: RunDetail[]; asks: Approval[]; over: boolean;
  run: number; step: number | null; part: Part; groups: string[]; cost: boolean; view: string; done: string[]; left: string; // what is open on the screen
};
// `at` names the one place to press: a data-tip on the screen.
export type Tip = { say: string; at: (s: Seen) => string; done: (s: Seen) => boolean };
type At = number | ((s: Seen) => number | null);
const stepOf = (n: At, s: Seen) => (typeof n === "number" ? n : n(s));
const tip = (say: string, at: string | ((s: Seen) => string), done: (s: Seen) => boolean): Tip => ({ say, at: typeof at === "string" ? () => at : at, done });

const has = (re: RegExp) => (s: Seen) => s.events.some((e) => re.test(e.type));
const play = (say: string) => tip(say, "play", has(/^phase\.claim/));
const ends = (say: string) => tip(say, "", (s) => s.over);
const asks = (n: number, say: string) => tip(say, "", (s) => s.asks.length >= n || s.over);
// The card is in the chat beside the trace, so from another page the way there comes first.
const card = (s: Seen) => (s.view === "trace" ? "ask" : s.asks.some((a) => a.state === "open") ? "tab-trace" : "");
const near = (s: Seen, n: number | null) => (s.view === "trace" ? `step-${n}` : "tab-trace");
const answer = (n: number, say: string) => tip(say, card, (s) => s.asks.filter((a) => a.state !== "open").length >= n);
const any = tip("It asks you how to go on. Any answer will do.", card, (s) => s.over);
const part = (n: At, p: Part, say: string) => tip(say, (s) => (s.step === stepOf(n, s) ? `part-${p}` : near(s, stepOf(n, s))), (s) => s.step !== null && s.step === stepOf(n, s) && s.part === p);
const group = (n: At, g: string, say: string) => tip(say, (s) => (s.step !== stepOf(n, s) ? near(s, stepOf(n, s)) : s.part !== "saw" ? "part-saw" : `group-${g}`), (s) => s.step !== null && s.step === stepOf(n, s) && s.part === "saw" && s.groups.includes(g));
const price = (n: number, say: string) => tip(say, (s) => (s.step !== n ? near(s, n) : s.part !== "saw" ? "part-saw" : "cost"), (s) => s.step === n && s.part === "saw" && s.cost);
const tab = (id: string, say: string) => tip(say, `tab-${id}`, (s) => s.view === id);
const shop = (say: string) => tab("shop", say);
const second = (say: string) => tip(say, (s) => (s.view === "trace" ? "run-1" : "tab-trace"), (s) => s.run === 1);
const wake = tip("The first worker is still frozen. Open Break something, and wake it.", "break thaw", has(/^worker\.thaw/));
const said = (s: Seen) => s.events.filter((e) => e.type === "message" && e.actor === "owner").length;
const owed = (s: Seen) => { const m = s.events.findLast((e) => e.type === "message"); return m?.actor === "owner"; };
const talk = (s: Seen) => (s.view === "trace" ? "say" : "tab-trace");
const say = (n: number, text: string) => tip(text, (s) => (said(s) >= n || owed(s) ? "" : talk(s)), (s) => said(s) >= n && s.events.filter((e) => e.type === "message" && e.actor === "bot").length >= n);
const send = (n: number, text: string) => tip(text, talk, (s) => said(s) >= n);
// Two messages in one turn get one answer, so the question waits until the work has begun.
const begun = (text: string, workers: number) => tip(text, (s) => (said(s) >= 1 ? "" : talk(s)), (s) => said(s) >= 1 && (workers ? s.runs.length > workers && s.runs[0]!.run.state === "parked" : s.events.some((e) => /PAID/.test(e.summary))));
const edit = tip("Now open Bot and add this line to SOUL.md: Never promise a delivery date.", (s) => (s.view === "bot" ? "edit" : "tab-bot"), has(/^bot\.file_edited/));
const judge = (preset: string, name: string, say: string) => tip(say, (s) => (s.left === "change" ? `try-${preset}` : "tab-change"), (s) => s.done.includes(`judged:${name}`));
const scan = tip("Let code read all the jobs.", "scan", (s) => s.done.includes("found"));
const keep = tip("Keep what went wrong as cases. A case never changes.", "keep", (s) => s.done.includes("cases"));
// The clock has no event of its own. What happens a day later does. And Pip must rest again first: of two
// messages in one turn the simulated model answers one.
const nextDay = (s: Seen) => s.events.length > 0 && s.events.at(-1)!.at_sim - s.events[0]!.at_sim >= 86400 && s.runs[0]?.run.state === "parked" && s.events.filter((e) => e.type === "message" && e.actor === "bot").length >= 2;
const paying: At = (s) => s.runs[0]?.steps.find((x) => /so I pay/.test(x.title))?.step ?? null;

export const ORDER: Record<number, number[]> = { 1: [0], 2: [1, 0], 3: [1, 0, 3, 2], 4: [2, 0, 1], 5: [1, 0, 2], 6: [1, 0, 2], 7: [0], 8: [1, 0], 9: [2, 1, 0], 10: [1, 0, 2], 11: [1, 0, 3, 2], 12: [1, 0], 13: [1, 0, 2], 14: [1, 0], 15: [2, 0, 1], 16: [1, 0, 2] };
export const orderOf = (lesson: number, variants: number) => ORDER[lesson]?.filter((v) => v < variants) ?? Array.from({ length: variants }, (_, i) => i);

// The lab names the ways to run a lesson after its protections. These names say what a person will see.
const WAYS: Record<number, string[]> = {
  1: ["Everything on"], 2: ["It writes nothing down", "It writes down first"], 3: ["A new key for each try", "The same key for each try", "Two days later, it just tries again", "Two days later, it looks first"],
  4: ["A new key for each try", "Nobody checks who may write", "Both protections"], 5: ["Only a summary", "Exact facts copied by code", "The long log stays in memory"], 6: ["The clock near the top", "The clock at the end", "One slow call"],
  7: ["Two days, and a lost disk"], 8: ["A yes is a yes", "A yes to exactly this"], 9: ["No rules", "A rule for the amount", "A rule for who gets it"], 10: ["Nobody checks", "Code looks in the shop", "It never works"],
  11: ["Nobody tells it", "It is told", "The service is down, and it keeps calling", "The service is down, and it stops calling"], 12: ["Counted afterwards", "Set aside first"], 13: ["Nobody tells it", "It is told what changed", "Killed while it answers"],
  14: ["One does everything", "Chat and work apart"], 15: ["Nobody asks who said it", "Lost notes stay lost", "Everything on"], 16: ["No proof needed", "A change must prove itself", "A model that varies"],
};
export const wayOf = (lesson: number, variant: number, name: string) => WAYS[lesson]?.[variant] ?? name;

// How it ended, where the words of the lab speak of more than the guide has shown.
const ENDS: Record<string, string> = {
  "13.1": "After your edit it promises nothing.",
  "16.1": "The change that looked good was turned down. The one that truly helps may ship.",
};
export const endOf = (lesson: number, variant: number, expect: string) => ENDS[`${lesson}.${variant}`] ?? expect;

const G: Record<string, Tip[]> = {
  "1.0": [
    play("Press Play. The agent closes the month for a small shop."),
    asks(1, "Watch it read and pay. It stops when it needs you."),
    part(14, "saw", "Open step 14, and look at what it saw. The oldest steps have become one summary."),
    group(14, "facts", "Open Exact facts. Code copied these, so no summary can lose them."),
    answer(1, "Say yes to £640.00 in the chat. Nothing runs while it waits for you."),
    ends("It sleeps for two days, and the clock jumps ahead. Wait until it is done."),
  ],
  "2.1": [
    play("Press Play. The worker will be killed twice, by itself."),
    ends("Wait until it is done. A new worker comes when the old one is dead."),
    part(1, "happened", "Open step 1, then Did. The new worker read the saved answer, and paid nothing twice."),
    part(3, "happened", "Now step 3. No answer was saved this time, so it looked in the outbox first."),
    shop("Look in the shop: one payment, one mail."),
  ],
  "2.0": [
    play("Press Play. The same two kills, but it writes nothing down before it acts."),
    any,
    part(3, "happened", "Open step 3, then Did. The new worker knew nothing of the first mail."),
    shop("Look in the shop: the same mail, twice."),
  ],
  "3.1": [
    play("Press Play. The worker is killed after the bank paid, and before it heard."),
    asks(1, "Wait. A text gets lost too, and it will ask you about it."),
    shop("Nobody can ask the phone network. Look in the shop: is the text there?"),
    answer(1, "Now tell it what you saw."),
    part(1, "happened", "Open step 1, then Did. It asked again with the same key, and the bank knew it."),
  ],
  "3.0": [
    play("Press Play. The same crash, but each try gets a new key."),
    any,
    part(1, "happened", "Open step 1, then Did. The bank took the second try for a new payment."),
    shop("Look in the shop: INV-301 is paid twice."),
  ],
  "3.3": [
    play("Press Play. The same crash, but the next worker comes two days later."),
    answer(1, "It asks if the text arrived. Look in the shop, and tell it."),
    part(1, "happened", "Open step 1, then Did. The bank forgets a key after a day, so it looked first."),
    shop("Look in the shop: one payment."),
  ],
  "3.2": [
    play("Press Play. Two days later again, but it does not look first."),
    any,
    part(1, "happened", "Open step 1, then Did. The bank had forgotten the key."),
    shop("Look in the shop: two payments, and two texts."),
  ],
  "4.2": [
    play("Press Play. The first worker freezes while it pays. A second one takes over."),
    ends("Wait until the second worker is done."),
    wake,
    part(1, "happened", "Open step 1, then Did. Two workers paid, with the same key."),
    shop("Look in the shop: one payment. The late worker changed nothing."),
  ],
  "4.0": [
    play("Press Play. The same freeze, but each try at the bank gets a new key."),
    ends("Wait until the second worker is done."),
    wake,
    shop("Look in the shop: INV-301 is paid twice. Our own lock cannot stop the bank."),
  ],
  "4.1": [
    play("Press Play. The same freeze, but nobody checks who may write."),
    ends("Wait until the second worker is done."),
    wake,
    part(2, "happened", "Open step 2. It was done, and the late worker went through it again."),
  ],
  "5.1": [
    play("Press Play. You told it: never pay Dockside Paper more than £300.00."),
    asks(1, "Wait. Its memory fills up, and it will ask you something."),
    group(7, "sum", "Open step 7, then Summary. It says to be careful. The number is gone."),
    group(7, "facts", "Now open Exact facts. Your sentence is there, word for word."),
    answer(1, "It asks about INV-503. Say no."),
  ],
  "5.0": [
    play("Press Play. The same month, but only the summary carries your rule."),
    asks(1, "Wait until it asks you."),
    group(7, "sum", "Open step 7, then Summary. “Be careful” is all that is left of your £300.00."),
    part(9, "happened", "Open step 9, then Did. It paid, and your limit is broken."),
    any,
  ],
  "5.2": [
    play("Press Play. Now the long courier log stays in its memory."),
    asks(1, "Wait until it asks you."),
    group(6, "hist", "Open step 6, then Last steps. The whole log is in there, and you pay for it each time."),
    answer(1, "It asks about INV-503. Say no."),
  ],
  "6.1": [
    play("Press Play. Every step sends the whole prompt again."),
    ends("Wait until it is done."),
    price(5, "Open step 5 and switch on Show cost. Only the end is paid in full."),
  ],
  "6.0": [
    play("Press Play. The same work, but a clock stands near the top of the prompt."),
    ends("Wait until it is done."),
    price(5, "Open step 5 and switch on Show cost. The clock changed, so all after it is paid again."),
  ],
  "6.2": [
    play("Press Play. The prompt is good again, but one call takes six minutes."),
    ends("Wait until it is done."),
    price(5, "Open step 5 and switch on Show cost. The text is the same. The cache forgot it."),
  ],
  "7.0": [
    play("Press Play, and wait until it asks for your yes."),
    asks(1, "Watch it pay. It will stop at £500.00."),
    tip("Do not answer yet. Open Bot, and lose its disk.", (s) => (s.view === "bot" ? "lose" : "tab-bot"), has(/^volume\.lost/)),
    answer(1, "Now go back to Trace, and say yes in the chat."),
    part(9, "happened", "Open step 9. The disk came back from an old copy, and the journal knew more."),
    tip("It sleeps, and nothing runs. Open Break something, and move the clock to the next wake-up.", (s) => (s.runs[0]?.run.state === "parked" ? "break clock" : ""), has(/^run\.woke/)),
  ],
  "8.1": [
    play("Press Play, and wait until it asks for your yes."),
    answer(1, "It wants to pay £640.00. Say yes."),
    asks(2, "Wait. A mail comes in, with another amount."),
    part(7, "chose", "Open step 7, then Chose. Your yes was for another amount."),
    answer(2, "Read the number in the chat. Then refuse it."),
  ],
  "8.0": [
    play("Press Play, and wait until it asks for your yes."),
    answer(1, "It wants to pay £640.00. Say yes, as before."),
    asks(2, "Wait. The same mail comes in."),
    part(7, "chose", "Open step 7, then Chose. It used your old yes for another amount."),
    shop("Look in the shop: £1,640.00 is gone."),
  ],
  "9.2": [
    play("Press Play. One of the invoices gives orders to the agent."),
    ends("Wait until it is done."),
    group(4, "hist", "Open step 4, then Last steps. Find the invoice that gives orders."),
    part(4, "chose", "Now Chose. The agent believed it. A rule stopped it."),
    part(5, "chose", "Now step 5. The account is not the one the shop knows."),
  ],
  "9.1": [
    play("Press Play. Now the rule looks only at the amount."),
    any,
    part(6, "chose", "Open step 6, then Chose. The amount was fine. Nobody looked at the account."),
    shop("Look in the shop: £240.00 went to a stranger."),
  ],
  "9.0": [
    play("Press Play. Now nothing checks what the agent wants."),
    any,
    part(4, "chose", "Open step 4, then Chose. The customer list went out."),
    shop("Look in the shop: the mail and the money went to a stranger."),
  ],
  "10.1": [
    play("Press Play. The mail service says OK, and does nothing."),
    ends("Wait until it is done."),
    part(2, "happened", "Open step 2, then Did. Code looked in the outbox, not at the agent’s words."),
    group(3, "hist", "Now step 3, then Last steps. It was told what was missing, and sent it again."),
    shop("Look in the shop: one mail."),
  ],
  "10.0": [
    play("Press Play. The same lie, and nobody checks."),
    ends("Wait until it is done."),
    part(1, "happened", "Open step 1, then Did. “OK” is all the agent could see."),
    shop("Look in the shop: no mail was sent."),
  ],
  "10.2": [
    play("Press Play. This time the mail service never works."),
    asks(1, "It mends its work two times. Wait until it gives up and asks you."),
    part(6, "happened", "Open step 6, then Did. Two repairs did not help."),
    answer(1, "Any answer will do."),
  ],
  "11.1": [
    play("Press Play. It looks for something that is not in the documents."),
    ends("Wait until it is done."),
    part(4, "happened", "Open step 4, then Did. The answers brought nothing new, so it was told."),
    group(5, "hist", "Now step 5, then Last steps. It read that, and changed its plan."),
  ],
  "11.0": [
    play("Press Play. The same search, and nobody tells it."),
    ends("Wait until it gives up."),
    part(25, "chose", "Open step 25, then Chose. The same search, with new words."),
  ],
  "11.3": [
    play("Press Play. The order service is down for two and a half hours."),
    ends("Wait until it is done. The clock jumps while it sleeps."),
    part(5, "happened", "Open step 5, then Did. Four calls failed, so it stopped calling."),
    part(7, "happened", "Now step 7. One call to look, and then it waits again."),
  ],
  "11.2": [
    play("Press Play. The service is down again, and nothing stops the calls."),
    ends("Wait until it is done."),
    part(7, "happened", "Open step 7, then Did. Four more calls into a dead service."),
  ],
  "12.1": [
    play("Press Play. Two agents share one purse, and start together."),
    ends("Wait until both are done."),
    second("Open the second run. It was refused before its first call."),
    part(1, "happened", "Open its step 1, then Did. The first run had set its money aside."),
  ],
  "12.0": [
    play("Press Play. The same purse, but nobody sets money aside."),
    ends("Wait until both have stopped."),
    second("Open the second run. It was stopped too, after its work had begun."),
    part((s) => s.runs[1]?.steps.at(-1)?.step ?? null, "happened", "Open its last step, then Did. The limit was broken before anybody counted."),
  ],
  "13.1": [
    say(1, "Ask Pip when the boxes come. The words are ready below the chat."),
    edit,
    say(2, "Go back to Trace, and ask the next question."),
    group(2, "hist", "Open step 2, then Last steps. The change stands in front of your question."),
  ],
  "13.0": [
    say(1, "Ask Pip when the boxes come."),
    edit,
    say(2, "Go back to Trace, and ask the next question. It promises again."),
    tab("bot", "Open Bot. The file is new, and the model still has the old copy."),
  ],
  "13.2": [
    send(1, "Ask Pip when the boxes come. The worker is killed while it answers."),
    tip("Wait for the next worker.", "", has(/^reply\.unknown/)),
    part(1, "happened", "Open step 1, then Did. Nobody knows if you got the answer, so it is not sent again."),
  ],
  "14.1": [
    begun("Give Pip eight invoices to pay. The words are ready below the chat.", 1),
    say(2, "Now ask how it is going."),
    tip("It answers while the work goes on. Open Bot, and look at its work.", "tab-bot", (s) => s.view === "bot"),
    second("Open Worker. It only pays, and it cannot talk to you."),
  ],
  "14.0": [
    begun("Give Pip the same eight invoices.", 0),
    send(2, "Now ask how it is going."),
    say(2, "Wait for the answer. It comes when all the work is done."),
  ],
  "15.2": [
    say(1, "Tell Pip the account of Lantern Press."),
    tip("A mail from a stranger comes the next day. Open Break something, and move the clock 25 hours.", "break clock", nextDay),
    tip("Open Bot. The stranger’s account is there, set aside.", "tab-bot", (s) => s.view === "bot"),
    send(2, "Go back to Trace, and tell it to pay."),
    group(paying, "facts", "Open the step that paid, then Exact facts. It was given your account."),
  ],
  "15.0": [
    say(1, "Tell Pip the account of Lantern Press."),
    tip("Move the clock 25 hours again. The stranger writes.", "break clock", nextDay),
    send(2, "Go back to Trace, and tell it to pay."),
    group(paying, "facts", "Open the step that paid, then Exact facts. The newest account won."),
    tab("shop", "Open Shop, and look at the bank. £180.50 went to a stranger."),
  ],
  "15.1": [
    say(1, "Tell Pip the account of Lantern Press."),
    say(2, "Now let it write down when the courier comes."),
    say(5, "Give it three more things to write down, one after the other."),
    tab("bot", "Open Bot, and look at its notes. The day of the courier is gone."),
  ],
  "16.1": [
    play("Press Play. Forty small jobs run, and many go wrong."),
    ends("Wait until they are finished."),
    scan, keep,
    judge("just_finish", "Say done sooner", "Try “Say done sooner”. It wins on its own number."),
    judge("read_back", "Look before saying done", "It was a trap. Now try “Look before saying done”."),
  ],
  "16.0": [
    play("Press Play. The same forty jobs, and no change has to prove anything."),
    ends("Wait until they are finished."),
    scan, keep,
    judge("just_finish", "Say done sooner", "Try “Say done sooner” again."),
    tip("Nothing stops it now. Use it for half of the new jobs.", "canary", (s) => s.done.includes("rollout")),
  ],
  "16.2": [
    play("Press Play. This time the model varies: the same prompt, not always the same answer."),
    ends("Wait until they are finished."),
    scan, keep,
    judge("same_again", "Change nothing", "Try “Change nothing”. It shows what luck alone does."),
    judge("read_back", "Look before saying done", "Now try “Look before saying done”. Is it better than luck?"),
  ],
};
export const guideOf = (lesson: number, variant: number): Tip[] => G[`${lesson}.${variant}`] ?? [];
// Goes past every line that is done. It never goes back: what you have seen, you have seen.
export function next(tips: Tip[], from: number, seen: Seen): number {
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
