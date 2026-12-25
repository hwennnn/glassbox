import assert from "node:assert/strict";
import { test } from "node:test";
import { buildAxis, buildBars, buildItems, kindOf, seqAt, twiceIn, worldAt, xOf } from "../src/lib/derive.ts";
import { diffLines } from "../src/lib/diff.ts";
import { buildStory } from "../fixtures/story.ts";
import type { LabEvent, World, WorldRow } from "../src/api/types.ts";

const story = buildStory("r");
const events: LabEvent[] = story.beats.map((b, i) => ({ ...b.event, seq: i + 1, session_id: "s", run_id: "r", at_real: 0 }));
const steps = { r: story.summaries };
const row = (id: string, more: object): WorldRow => ({ id, op_id: null, run_id: null, step: null, at_sim: 10, ...more });

test("the fixture is a 30-step run with a crash, a compaction, an approval and a sleep", () => {
  assert.equal(story.details.length, 30);
  const kinds = new Set(events.map((e) => kindOf(e.type)));
  for (const k of ["crash", "takeover", "unknown", "settled", "compaction", "approval", "sleep", "wake"] as const) assert.ok(kinds.has(k), k);
});
test("the cached part of a prompt is always a prefix", () => {
  for (const d of story.details) {
    const marks = d.context!.blocks.map((b) => b.cache === "read");
    assert.equal(marks.lastIndexOf(true) + 1, marks.filter(Boolean).length, `step ${d.step}`);
  }
});
test("a sleep of days is one gap row, and it is wide but not endless", () => {
  const gaps = buildItems(events, steps, null, "waits", "").filter((i) => i.kind === "gap");
  assert.ok(gaps.some((g) => g.kind === "gap" && g.seconds > 2 * 86400 && g.why === "asleep"));
  const axis = buildAxis(events);
  const parked = events.find((e) => e.type === "run.parked")!.seq;
  const width = xOf(axis, parked + 1) - xOf(axis, parked);
  assert.ok(width > 0.05 && width < 0.4, String(width));
});
test("a place on the axis leads back to the same event", () => {
  const axis = buildAxis(events);
  for (const e of events) assert.equal(seqAt(axis, xOf(axis, e.seq)), e.seq);
});
test("a step that changed hands has a bar in both lanes", () => {
  assert.deepEqual(buildBars(events).filter((b) => b.step === 11).map((b) => b.worker), ["w1", "w2"]);
});
test("trouble shows the crash and hides quiet steps", () => {
  const seen = buildItems(events, steps, null, "trouble", "").flatMap((i) => (i.kind === "step" ? [i.step.step] : []));
  assert.deepEqual(seen, [11, 25]);
});
test("the same payment twice is found by its content, not its id", () => {
  const rows = [row("P-1", { payee: "A", amount: 5, ref: "I" }), row("P-2", { payee: "A", amount: 5, ref: "I" }), row("P-3", { payee: "A", amount: 6, ref: "J" })];
  assert.deepEqual([...twiceIn("bank", rows)], ["P-1", "P-2"]);
});
test("looking back hides later rows and gives the bank its money back", () => {
  const w: World = { bank_balance: 90, bank: [row("a", { amount: 3, at_sim: 5 }), row("b", { amount: 7, at_sim: 15 })], mail: [], texts: [], orders: [], inbox: [], documents: [] };
  const then = worldAt(w, 10);
  assert.equal(then.bank.length, 1);
  assert.equal(then.bank_balance, 97);
});
test("a line diff keeps what is the same", () => {
  assert.deepEqual(diffLines("a\nb\nc", "a\nx\nc").map((l) => l.op), ["same", "del", "add", "same"]);
});
