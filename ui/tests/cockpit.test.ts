import assert from "node:assert/strict";
import { test } from "node:test";
import type { Cockpit } from "../src/api/types.ts";
import { columns, inOrder, sayBudget, sayContext, sayGuards, sayHealth, spent } from "../src/lib/cockpit.ts";

const context: Cockpit["context"] = { window: 6000, room: 5300, line: 3975, keep_steps: 4, refused: [], squeezes: [], calls: [{ step: 1, tokens: 1500, layers: { rules: 400, tools: 300, turn: 600, task: 200 } }] };
const squeeze = { id: "c1", step: 9, up_to_step: 4, why: "", before: 4100, after: 2300, gone: [], summary: "", kept: [] };
const budget: Cockpit["budget"] = { limit: 0.5, used: 0.1, held: 0, shared: null, calls: [], refused: null, reserves: true };
const guard = (name: string, on: boolean, hits: number) => ({ name, on, about: "", without: "", hits: Array.from({ length: hits }, (_, i) => ({ run_id: "r1", step: i, event_seq: i, what: "" })) });
const health: Cockpit["health"] = { undone: null, state: "running", worker: { id: "w-32", n: 2, state: "alive", beat_at: null }, lease_left: 24, lease_seconds: 30, wake_at: null, wait_reason: null, idle_steps: 0, idle_limit: 3, nudges: 0, retries: 0, takeovers: 0, step: 5, max_steps: 80 };
const play = { pause_mode: "play" } as const;

test("context: how full, where it squeezes, and what the last squeeze took", () => {
  assert.equal(sayContext({ ...context, calls: [] }).value, "Empty");
  assert.deepEqual([sayContext(context).value, sayContext(context).note], ["25% full", "squeezes at 66%"]);
  assert.equal(sayContext({ ...context, squeezes: [squeeze] }).note, "squeezed at step 9");
  assert.match(sayContext({ ...context, squeezes: [squeeze] }).more!, /from 4,100 to 2,300 tokens/);
  const [one] = columns({ ...context, squeezes: [{ ...squeeze, step: 1 }] });
  assert.ok(one!.squeezed);
  assert.deepEqual(one!.parts.map((p) => [p.key, p.from, p.tokens]), [["rules", 0, 700], ["hist", 700, 600], ["task", 1300, 200]]);
});

test("budget: used, held, near the limit, and stopped at it", () => {
  assert.deepEqual([sayBudget(budget, false).value, sayBudget(budget, false).tone], ["$0.10 of $0.50", ""]);
  assert.equal(sayBudget({ ...budget, held: 0.02 }, false).note, "$0.02 held for a call");
  assert.equal(sayBudget({ ...budget, used: 0.41 }, false).tone, "warn");
  assert.equal(sayBudget({ ...budget, refused: { step: 3, summary: "", shared: false, free: 0, needs: 0.01 } }, true).value, "Stopped at the limit");
});

test("one purse for all runs: how much of it is gone, and when it broke", () => {
  const shared = { limit: 0.055, used: 0.03, held: 0.02 };
  assert.equal(sayBudget({ ...budget, shared }, false).note, "$0.02 set aside");
  assert.equal(sayBudget({ ...budget, shared: { ...shared, held: 0 } }, false).note, "this run $0.10");
  assert.equal(sayBudget({ ...budget, shared }, false).value, "$0.03 of $0.0550");
  assert.deepEqual([sayBudget({ ...budget, shared: { ...shared, used: 0.0602 } }, true).value, sayBudget({ ...budget, shared: { ...shared, used: 0.0602 } }, true).tone], ["Over the shared limit", "bad"]);
});

test("money by step: a summary and a lost answer are named, and the cached share leaves the lost one out", () => {
  const call = { step: 4, purpose: "step", estimate: 1000, tok_input: 200, tok_cached: 800, tok_written: 0, tok_output: 50, cost: 0.01, answered: true };
  const lost = { ...call, tok_input: null, tok_cached: null, tok_written: null, tok_output: null, cost: 0.02, answered: false };
  const [row] = spent([call, { ...call, purpose: "compact", tok_input: 1000, tok_cached: 0 }, lost]);
  assert.equal(row!.what, "one answer, a summary, 1 without an answer");
  assert.equal(row!.cost.toFixed(2), "0.04");
  assert.equal(row!.cached, 0.4);
});

test("guards: how many did something, and a hole is easy to see", () => {
  const all = [guard("a", true, 0), guard("b", true, 2), guard("c", false, 0)];
  assert.deepEqual(sayGuards(all, "r1"), { value: "1 off, 1 stepped in", short: "1 off", note: "", more: "", tone: "warn" });
  assert.equal(sayGuards([guard("a", true, 0)], "r1").value, "1 of 1 on");
  assert.deepEqual(inOrder(all).map((g) => g.name), ["c", "b", "a"]);
});

test("health: alive, dead, frozen, stuck, waiting, asleep, stopped", () => {
  const say = (more: Partial<Cockpit["health"]>, stopped = false) => sayHealth({ ...health, ...more }, play, stopped).value;
  assert.equal(sayHealth(health, play, false).note, "lease 24 s");
  assert.equal(say({}), "Worker 2 is alive");
  assert.equal(say({ worker: { id: "w-31", n: 1, state: "gone", beat_at: null } }), "Worker 1 is gone");
  assert.equal(say({ worker: { id: "w-31", n: 1, state: "frozen", beat_at: null } }), "Worker 1 is frozen");
  assert.equal(say({ idle_steps: 2 }), "No progress for 2 steps");
  assert.equal(say({ state: "needs_you" }), "Waits for you");
  assert.equal(say({ state: "parked" }), "Asleep until mail comes");
  assert.equal(say({}, true), "Everything is stopped");
  assert.equal(say({ state: "done" }, true), "Finished");
});

test("what the bar says is true for this run: refused for the money of all, a guard of another run, a job taken back", () => {
  const no = sayBudget({ ...budget, used: 0, refused: { step: 1, summary: "", shared: true, free: 0.01, needs: 0.045 } }, true);
  assert.deepEqual([no.value, no.note, no.tone], ["Refused, too little left", "needs $0.0450, $0.01 was free", "bad"]);
  assert.equal(sayBudget({ ...budget, used: 0.6 }, true).tone, "bad");
  const other = sayGuards([guard("a", true, 1)], "r2");
  assert.deepEqual([other.value, other.note], ["1 of 1 on", "1 stepped in, in another run"]);
  const back = (undone: boolean) => sayHealth({ ...health, state: "failed", undone }, play, false);
  assert.deepEqual([back(true).value, back(true).tone], ["Not done, all taken back", ""]);
  assert.deepEqual([back(false).value, back(false).note, back(false).tone], ["Failed", "not cleanly taken back", "bad"]);
});
