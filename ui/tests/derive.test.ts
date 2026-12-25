import assert from "node:assert/strict";
import { test } from "node:test";
import { twiceIn, worldAt } from "../src/lib/derive.ts";
import { pathOf } from "../src/lib/path.ts";
import { diffLines } from "../src/lib/diff.ts";
import * as adapt from "../src/api/adapt.ts";
import { buildStory } from "../fixtures/story.ts";
import type { StepDetail, World, WorldRow } from "../src/api/types.ts";

const story = buildStory("r");
const row = (id: string, more: object): WorldRow => ({ id, op_id: null, run_id: null, step: null, at_sim: 10, ...more });

test("the cached part of a prompt is always a prefix", () => {
  for (const d of story.details) {
    const marks = d.context!.blocks.map((b) => b.cache === "read");
    assert.equal(marks.lastIndexOf(true) + 1, marks.filter(Boolean).length, `step ${d.step}`);
  }
});
test("twice means two rows of one operation, not two equal texts", () => {
  const again = [row("P-1", { op_id: "r1:1:0", ref: "I" }), row("P-2", { op_id: "r1:1:0", ref: "I" }), row("P-3", { op_id: "r1:2:0", ref: "J" })];
  assert.deepEqual([...twiceIn(again)], ["P-1", "P-2"]);
  const noted = [2, 4, 6, 8, 10].map((n) => row(`T-${n}`, { op_id: `r1:${n}:0`, to: "you", text: "Noted." }));
  assert.equal(twiceIn(noted).size, 0, "five answers to five messages are five actions");
});
test("looking back hides later rows and gives the bank its money back", () => {
  const w: World = { bank_balance: 90, bank: [row("a", { amount: 3, at_sim: 5 }), row("b", { amount: 7, at_sim: 15 })], mail: [], texts: [], orders: [], inbox: [], documents: [], breakers: [] };
  const then = worldAt(w, 10);
  assert.equal(then.bank.length, 1);
  assert.equal(then.bank_balance, 97);
});
test("money and names of the services become what the screen shows", () => {
  const w = adapt.world({ bank: { account: [{ balance: 100 }], payments: [{ id: "P-1", payee: "A", amount: 1250, reference: "I", op_id: "r1:7:0", at: 5 }] }, mail: [], texts: [], orders: [{ id: "O", op_id: null, at: 1 }], inbox: [], documents: [], breakers: [] });
  assert.equal(w.bank_balance, 1);
  assert.deepEqual([w.bank[0]!.amount, w.bank[0]!.ref, w.bank[0]!.run_id, w.bank[0]!.step], [12.5, "I", "r1", 7]);
  assert.equal(w.orders[0]!.step, null);
});
test("a line diff keeps what is the same", () => {
  assert.deepEqual(diffLines("a\nb\nc", "a\nx\nc").map((l) => l.op), ["same", "del", "add", "same"]);
});
test("the way of a step is at most six names, and the thing that stopped it keeps its name", () => {
  const p = (name: string, summary: string, status = "ok") => ({ name, summary, status, event_seq: 1, ms_sim: name === "send" ? 4000 : 0 }) as StepDetail["phases"][number];
  const path = pathOf([p("claim", "w-2 took over"), p("deliver", ""), p("recall", ""), p("assemble", ""), p("compact", "5000 -> 2000 tokens"), p("send", ""), p("decide", ""), p("gate", "bank_pay: deny, because x", "fail"), p("intent", "bank_pay"), p("result", "DENIED", "fail"), p("checkpoint", "")]);
  assert.ok(path.some((d) => d.name === "a rule said no" && d.tone === "bad"));
  const short = pathOf([p("claim", "w-2 took over"), p("compact", "5000 -> 2000 tokens"), p("send", ""), p("intent", "bank_pay"), p("perform", "bank_pay"), p("send", ""), p("gate", "bank_pay: deny, because x", "fail"), p("check", "", "fail")]);
  assert.ok(short.length <= 6);
  assert.ok(["a new worker took over", "a rule said no", "a check failed"].every((n) => short.some((d) => d.name === n)));
});
