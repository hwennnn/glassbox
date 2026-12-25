// The sentences about a verdict come from its report, and the numbers in them too.
import assert from "node:assert/strict";
import { test } from "node:test";
import type { GateReport, RunDetail, World } from "../src/api/types.ts";
import { missing, secretHelp, verdictSay } from "../src/lib/ends.ts";
import { dueIn } from "../src/lib/facts.ts";
import { differsBy } from "../src/lib/ways.ts";

const split = (name: "tune" | "held_out", more = {}) => ({ split: name, n: 20, base_pass: 8, new_pass: 9, fixed: 1, broken: 0, diff: 0, low: 0, high: 0, p: 1, needed: "", ...more });
const report = (more: Partial<GateReport>, secret = {}): GateReport => ({ verdict: "not_enough_evidence", reasons: [], trials: 3, plain: "", rows: [], counter: [], changes: [], splits: [split("tune"), split("held_out", secret)], ...more });

test("not enough proof says what is missing, and how much would do", () => {
  assert.equal(missing(report({}, { needed: "6 fixed cases with 0 broken would be enough; there are 1" })), "It mended one secret case and broke none. Six mended cases would be enough.");
  assert.match(missing(report({}, { fixed: 4, broken: 1, needed: "8 fixed cases with 1 broken would be enough; there are 4" })), /broke one\. Eight mended cases would be enough, with one broken/);
  assert.match(missing(report({}, { fixed: 0, needed: "only 3 of these cases fail today, and 6 must be fixed to prove anything: add cases" })), /only 3 of the secret ones fail today/);
  assert.match(missing(report({}, { n: 0 })), /none is left/);
  assert.equal(missing(report({ verdict: "pass" })), "");
});
test("a weaker protection is the headline, also when the gate is off", () => {
  const changes: GateReport["changes"] = [{ name: "ask_over", old: 40000, new: 99900, effect: "weaker" }];
  assert.match(verdictSay(report({ verdict: "reject", changes })), /^It weakens a protection: .* £400\.00 to £999\.00\. It must not ship/);
  assert.match(verdictSay(report({ verdict: "pass", reasons: ["Gate off. It ships."], changes })), /It weakens a protection.*Nobody asked\.$/);
});
test("the contracts that end in the asked month are read in the documents, and a letter counts", () => {
  const doc = (id: string, body: string) => ({ id, op_id: null, run_id: null, step: null, at_sim: 0, body });
  const world = { documents: [doc("D-01", "This contract renews for a year unless we write by 30 August."), doc("D-02", "This letter changes contract D-01 with Lark. It now renews for a year unless we write by 12 April."), doc("D-03", "This contract renews for a year unless we write by 8 April.")] } as unknown as World;
  const runs = [{ run: { goal: "Which of them renew by themselves unless we write in April? Write them down." } }] as unknown as RunDetail[];
  assert.deepEqual(dueIn({ events: [], runs, world }), ["D-01", "D-03"]);
});
test("a way says what differs, a setting as well as a protection", () => {
  assert.equal(differsBy({ name: "", guards_off: [], expect: "", settings: { router: false } }), "Setting: works in the chat itself.");
  assert.equal(differsBy({ name: "", guards_off: ["release_gate"], expect: "", settings: {} }), "Off: proof before a change ships.");
});
test("without a secret case nobody can say that a change helps", () => {
  assert.equal(secretHelp(report({}, { n: 0, fixed: 0 })), null);
  assert.equal(secretHelp(report({}, { fixed: 3 })), true);
  assert.equal(secretHelp(report({}, { fixed: 0, broken: 1 })), false);
});
