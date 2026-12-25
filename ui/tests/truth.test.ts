// A sentence on the screen comes from a row that says so, also when the lesson is played in another order.
import assert from "node:assert/strict";
import { test } from "node:test";
import type { LabEvent, RunDetail, World, WorldRow } from "../src/api/types.ts";
import { endOf } from "../src/lib/ends.ts";
import { twiceSaid, type Facts } from "../src/lib/facts.ts";
import { guideOf, next, type Seen } from "../src/lib/guides.ts";
import { buildLine } from "../src/lib/story.ts";

let seq = 0;
const event = (type: string, summary: string, more: Partial<LabEvent> = {}): LabEvent => ({ seq: ++seq, session_id: "s1", run_id: "r1", step: 1, type, actor: "engine", status: "ok", summary, payload_ref: null, at_sim: seq, at_real: 0, ...more });
const owner = (text: string) => event("message", text, { run_id: null, step: null, actor: "owner" });
const bot = (text: string) => event("message", text, { actor: "bot" });
const run = (id: string, state = "done", steps = [1]): RunDetail => ({ run: { id, state, agent: "pip", budget_used: 0.01 }, worker: null, approvals: [], steps: steps.map((step) => ({ step, title: "", at_sim: step, first_seq: step, last_seq: step, phases: [], badges: [], cost: 0, inherited_from: null })) }) as unknown as RunDetail;
const row = (id: string, op: string | null, more: object): WorldRow => ({ id, op_id: op, run_id: op?.split(":")[0] ?? null, step: op ? Number(op.split(":")[1]) : null, at_sim: 1, ...more });
const world = (more: Partial<World>): World => ({ bank_balance: 0, bank: [], mail: [], texts: [], orders: [], inbox: [], documents: [], breakers: [], ...more });
const none = { notes: null, improve: null };

test("lesson 15 without a payment ends on the notes, and says nothing of money", () => {
  const f: Facts = { events: [owner("Write down: The courier comes on Tuesdays."), owner("Write down: Alice prefers email.")], runs: [run("r1", "parked")], world: world({}) };
  const lost = endOf(15, f, { ...none, notes: "- Alice prefers email." });
  assert.equal(lost.ok, false);
  assert.match(lost.say, /one is gone: “The courier comes on Tuesdays”/);
  assert.doesNotMatch(lost.say, /paid|payment|£/);
  assert.equal(endOf(15, f, { ...none, notes: "- The courier comes on Tuesdays.\n- Alice prefers email." }).ok, true);
});
test("lesson 14 says how far the work was when the answer came, not that it was still going on", () => {
  const paid = (n: number) => event("phase.result", `bank_pay: 200 OK. PAID INV-20${n}`, { run_id: "r2", step: n });
  const bank = [1, 2].map((n) => row(`P-${n}`, `r2:${n}:0`, { amount: 5, payee: "A" })), runs = [run("r1", "parked"), run("r2", "done", [1, 2])];
  const early: Facts = { events: [owner("Pay INV-201 and INV-202"), bot("A worker is on it"), paid(1), owner("How is it going?"), bot("One is paid"), paid(2)], runs, world: world({ bank }) };
  assert.match(endOf(14, early, none).say, /1 of 2 invoices was paid/);
  const late: Facts = { ...early, events: [owner("Pay INV-201 and INV-202"), bot("A worker is on it"), paid(1), paid(2), owner("How is it going?"), bot("I see no work running.")] };
  assert.match(endOf(14, late, none).say, /all 2 invoices were paid already/);
});
test("a double is counted from one operation, in every lesson that speaks of the shop", () => {
  const twice: Facts = { events: [], runs: [run("r1")], world: world({ bank: [row("P-1", "r1:1:0", { ref: "INV-1", amount: 5 }), row("P-2", "r1:1:0", { ref: "INV-1", amount: 5 })] }) };
  assert.deepEqual(endOf(3, twice, none), { say: "The shop has two payments. INV-1 was paid twice.", ok: false });
  const noted: Facts = { events: [], runs: [run("r1")], world: world({ texts: [2, 4].map((n) => row(`T-${n}`, `r1:${n}:0`, { text: "Noted." })) }) };
  assert.equal(endOf(3, noted, none).ok, true);
});
test("a line of the guide whose proof never came is skipped", () => {
  const seen = (more: Partial<Seen>): Seen => ({ events: [], runs: [run("r1")], world: world({}), asks: [], over: true, run: 0, step: null, part: "saw", groups: [], cost: false, view: "trace", left: "", done: [], ...more });
  const line = guideOf(2, 1)[2]!; // "The new worker read the saved answer"
  assert.equal(line.done(seen({})), true, "nobody was killed, so there is nothing to show");
  const back = seen({ events: [event("phase.result", "Already in the journal: read back, not done again", { step: 1 })] });
  assert.equal(line.done(back), false);
  assert.match(line.say(back), /^Open step 1,/);
});
test("the steps show the contract, the note, the verdict, and that a shift is not the end", () => {
  const at = (type: string, summary: string, status: LabEvent["status"] = "ok") => event(type, summary, { status, step: type === "run.done" ? 1 : 1 });
  const between = (type: string, summary: string) => event(type, summary, { run_id: null, step: null });
  const events = [at("job.planned", "6 items. Done means: Each order has the status \"moved\"."), at("job.note", "DONE: ORD-61. NEXT: ORD-62."), at("job.checked", '5 of 6 hold. FAIL ORD-64 | it is "old courier", version 1', "fail"), at("run.done", "Done: 0 of 0 checks hold in the world"), between("job.session", "job1: next is a worker, r2")];
  const words = buildLine(run("r1"), events, {}).map((r) => `${r.text}: ${r.small}`).join("\n");
  assert.match(words, /what done means: Each order has the status/);
  assert.match(words, /note for the next shift: DONE: ORD-61/);
  assert.match(words, /sent it back: 5 of 6 are right. Not this one: ORD-64: it is "old courier"/);
  assert.match(words, /This shift is over: the job goes on/);
  assert.match(words, /Next comes a new worker/);
});
test("a worker that failed did not report back", () => {
  const texts = buildLine(run("r1"), [event("dispatch.ended", "disp1: failed: run r2 is failed", { step: null })], {}).map((r) => r.text);
  assert.equal(texts.at(-1), "The worker failed");
});
test("lesson 20 answered before the new program came is neither praised nor blamed", () => {
  const f: Facts = { events: [event("run.done", "Done: 3 of 3 checks hold in the world")], runs: [run("r1")], world: world({ orders: [row("ORD-77", "r1:4:0", { status: "paid" })] }) };
  const early = endOf(20, f, none);
  assert.equal(early.ok, null);
  assert.match(early.say, /You answered before the new program went live.*Start again/);
  assert.equal(endOf(20, { ...f, events: [event("program.released", "Program 2 is live"), ...f.events] }, none).ok, true);
});
test("a run that you stopped gets no verdict, and the guide shows nothing more of it", () => {
  const f: Facts = { events: [event("run.cancelled", "Cancelled.")], runs: [run("r1", "cancelled")], world: world({ orders: [row("ORD-77", null, { status: "late" })] }) };
  for (const lesson of [2, 20, 21]) assert.deepEqual(endOf(lesson, f, none), { say: "You stopped it, so there is no result to judge. Start again to see it to the end.", ok: null });
  const tips = guideOf(20, 0), seen: Seen = { ...f, asks: [], over: true, run: 0, step: null, part: "saw", groups: [], cost: false, view: "trace", left: "", done: [] };
  assert.equal(next(tips, 1, seen), tips.length);
});
test("one invoice paid by two runs was paid twice, in the shop and at the end of a lesson", () => {
  const pay = (id: string, op: string, amount = 15) => row(id, op, { ref: "INV-2330", payee: "North Quay Couriers", amount }), two = [pay("P-1", "r3:1:0"), pay("P-2", "r4:1:0")];
  assert.equal(twiceSaid({ events: [], runs: [], world: world({ bank: two }) }), "INV-2330 was paid twice");
  assert.equal(twiceSaid({ events: [], runs: [], world: world({ bank: [two[0]!, pay("P-2", "r3:2:0", -15)] }) }), "", "paid once and paid back once is no double");
});
const RINGS = (start: number, days: number[]) => days.map((n) => event("alarm.rang", `Scheduler A rang for day ${n}`, { at_sim: start + n * 86400, run_id: `r${n + 1}` }));
const mornings = (start: number, days: number[], paid: number[]): Facts => ({ events: RINGS(start, days), runs: days.map((n) => run(`r${n + 1}`)), world: world({ bank: paid.map((n, i) => row(`P-${i}`, `r${i}:1:0`, { ref: `INV-23${String(new Date((start + n * 86400) * 1000).getUTCDate()).padStart(2, "0")}`, payee: "N", amount: 15 })) }) });
const FRIDAY = Date.UTC(2026, 2, 27, 8) / 1000, LATER = Date.UTC(2026, 3, 8, 13) / 1000; // a Wednesday
test("lesson 23 gives no verdict before the last morning", () => {
  const early = endOf(23, mornings(FRIDAY, [0], [0]), none);
  assert.equal(early.ok, null);
  assert.equal(early.say, "Not all four mornings have come yet, and one payment is made. Wait for the last one.");
});
test("lesson 23 reads its days from its own session, also when the clock started later", () => {
  assert.deepEqual(endOf(23, mornings(LATER, [0, 1, 2, 3], [0, 1, 2, 3]), none), { say: "Four mornings, four payments.", ok: true });
  assert.deepEqual(endOf(23, mornings(LATER, [0, 3], [0, 0, 3]), none), { say: "Wednesday was paid twice. Thursday and Friday were not paid.", ok: false });
});
