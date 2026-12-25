// The tree of a run and its time line, on what the real lab once said (see story.test.ts), and the small
// functions behind the two-column diff and the views of lessons 17 to 19.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import { run, type RawRun } from "../src/api/adapt.ts";
import type { LabEvent, World, WorldRow } from "../src/api/types.ts";
import { diffLines, pairs } from "../src/lib/diff.ts";
import { glanceOf } from "../src/lib/glance.ts";
import { digestsOf, planOf, shelfOf } from "../src/lib/own.ts";
import { buildLine } from "../src/lib/story.ts";
import { axisOf, buildTrace, spansIn, workingTime, type Happening } from "../src/lib/trace.ts";
import { tell, type Call } from "../src/lib/words.ts";

const said = JSON.parse(readFileSync(new URL("recorded/lines.json", import.meta.url), "utf8")) as Record<string, { guards: Record<string, boolean>; events: LabEvent[]; runs: Record<string, RawRun> }>;
const tree = (name: string) => { const s = said[name]!, r = run(Object.values(s.runs)[0]!); return { r, items: buildTrace(r, s.events, buildLine(r, s.events, s.guards), s.guards) }; };

test("a step that two workers had a hand in has two rows, and one price", () => {
  const { r, items } = tree("2.1"), spans = spansIn(items);
  const shared = spans.filter((s) => s.tries > 1), step = shared[0]!.step.step, halves = spans.filter((s) => s.step.step === step);
  assert.ok(halves.length > 1);
  assert.deepEqual(halves.map((s) => s.last), [...halves.slice(1).map(() => false), true]);
  assert.notEqual(halves[0]!.worker, halves.at(-1)!.worker);
  assert.equal(new Set(spans.map((s) => s.step.step)).size, r.steps.length, "no step gets lost");
  const total = spans.reduce((a, s) => a + (s.cost ?? 0), 0), real = r.steps.reduce((a, s) => a + s.cost, 0);
  assert.ok(Math.abs(total - real) < 1e-9, "the rows add up to the cost of the run");
});
test("what was read back looks different from what was done", () => {
  const back = spansIn(tree("2.1").items).filter((s) => s.back);
  assert.ok(back.length > 0);
  assert.ok(back[0]!.pieces.some((p) => p.back && /not done again|no tokens/.test(p.small)));
});
test("a death and a take-over are lines of their own, with the workers of this run counted from one", () => {
  const events = tree("2.1").items.filter((i): i is Happening => i.type === "event").map((e) => e.text);
  assert.ok(events.includes("Worker 1 was killed"), events.join("\n"));
  assert.ok(events.includes("Worker 2 took over"));
});
test("the glance names what cut in and what put it right, in order, and counts every quiet step once", () => {
  const { r, items } = tree("2.1"), g = glanceOf(r, items, null), texts = g.marks.map((m) => m.text);
  assert.ok(texts.indexOf("Worker 1 was killed") >= 0 && texts.indexOf("Worker 1 was killed") < texts.indexOf("Worker 2 took over"), texts.join("\n"));
  assert.equal(g.marks.reduce((a, m) => a + m.steps, 0) + g.after, r.steps.length);
  assert.equal(g.more, 0);
  const few = glanceOf(r, items, null, 2);
  assert.equal(few.marks.length, 2);
  assert.equal(few.more, g.marks.length - 2);
  assert.ok(few.marks.some((m) => m.look === "bad"), "what went wrong is the last to be left out");
});
test("idle time is cut out of the axis, and work never runs backwards", () => {
  // The recorded lesson does not sleep, so from its fifth step on it is moved to two days later.
  const spans = spansIn(tree("7.0").items).map((s, i) => { const d = i < 5 ? 0 : 172800; return { ...s, from: s.from + d, to: s.to + d, pieces: s.pieces.map((p) => ({ ...p, from: p.from + d, to: p.to + d })) }; }), axis = axisOf(spans.flatMap((s) => s.pieces));
  const all = spans.at(-1)!.to - spans[0]!.from, work = workingTime(spans);
  assert.ok(all > 86400 && work < 3600, `${all} s in all, ${work} s of work`);
  assert.ok(axis.gaps.length > 0);
  const xs = spans.flatMap((s) => [s.from, s.to]).sort((a, b) => a - b).map(axis.x);
  assert.ok(xs.every((x, i) => x >= 0 && x <= 1.0001 && (i === 0 || x >= xs[i - 1]! - 1e-9)));
});
test("two columns: a changed line stands beside the line that came for it", () => {
  assert.deepEqual(pairs(diffLines("a\nb\nc", "a\nB\nc\nd")), [["a", "a"], ["b", "B"], ["c", "c"], [null, "d"]]);
});

test("the shelf is read from both kinds of prompt", () => {
  const want = [{ name: "book-club", line: "Use when a group reads." }, { name: "lost-parcel", line: "Use when it is lost." }];
  assert.deepEqual(shelfOf("SKILLS, one line each.\n- book-club: Use when a group reads.\n- lost-parcel: Use when it is lost."), want);
  assert.deepEqual(shelfOf("SKILLS, all of them in full.\n\nSKILL book-club\nUse when a group reads.\n1. Ask: how many?\n\nSKILL lost-parcel\nUse when it is lost.\n1. Look."), want);
});
test("a helper: which line was refused, and which part nobody read", () => {
  const goal = (s: string) => `Read these contracts: ${s}. For each one, find the day.`;
  const line = "D-02 | 1 May | D-02 | write by 1 May";
  const runs = [{ id: "r2", goal: goal("D-01, D-02"), state: "done", lines: ["D-01 | 1 May | D-01 | write by 1 May", line] }, { id: "r3", goal: goal("D-03, D-04"), state: "failed", lines: null }];
  const checked = digestsOf(runs, "HELPERS HAVE ENDED\nD-01 | 1 May | D-01 | write by 1 May | E7\nREFUSED D-02: the helper never read D-02. Open it yourself.");
  assert.deepEqual(checked[0]!.lines.map((l) => l.no), ["", "the helper never read D-02"]);
  assert.deepEqual(checked.map((h) => [h.checked, h.lost]), [[true, false], [true, true]]);
  const again = digestsOf([...runs, { id: "r4", goal: goal("D-03, D-04"), state: "done", lines: [line] }], null);
  assert.deepEqual(again.map((h) => [h.again, h.lost]), [[false, false], [false, false], [true, false]], "a second try closes the gap");
});
test("a plan: moved is what the shop says, and every mail is counted", () => {
  const row = (id: string, more: object): WorldRow => ({ id, op_id: null, run_id: null, step: null, at_sim: 0, ...more });
  const plan = planOf([row("ORD-61", { status: "moved", run_id: "r2", step: 3 }), row("ORD-62", { status: "old courier" })], [row("O-1", { subject: "New courier for ORD-61", run_id: "r2", step: 2 }), row("O-2", { subject: "New courier for ORD-61", run_id: "r3", step: 1, at_sim: 5 })], [{ run: "r4", step: 2, lines: ["PASS ORD-61 | moved", "FAIL ORD-62 | old courier"] }]);
  assert.deepEqual(plan.map((x) => [x.moved, x.run, x.mails.length, x.found.map((f) => f.ok)]), [[true, "r2", 2, [true]], [false, null, 0, [false]]]);
});
test("a tool that this app does not know never hides one that it does", () => {
  const call = (tool: string, line: string): Call => ({ tool, line, state: "done", because: "" });
  assert.equal(tell([call("brand_new", "OK"), call("order_set", "ORDER ORD-61 | paper | Dockside Paper | moved | version 2")], "x").text, "Changed order ORD-61");
  assert.equal(tell([call("skill_write", "NOT TAKEN: It breaks a case. Write it better, or leave it.")], "x").text, "Wrote a new skill, and it was refused");
});
test("a worker that read the journal back and crashed did not go on", () => {
  const s = said["2.1"]!, r = run(Object.values(s.runs)[0]!), last = s.events.findLast((e) => e.type === "phase.result" && e.status === "skipped")!;
  const crash = { ...last, type: "worker.crashed", summary: "w-2 crashed: DoesNotFit: text_send", status: "fail" } as LabEvent;
  const names = (events: LabEvent[]) => spansIn(buildTrace(r, events, buildLine(r, events, s.guards), s.guards)).filter((x) => x.back).map((x) => x.text);
  assert.ok(names(s.events).includes("Read it back, then went on"));
  const broken = names(s.events.flatMap((e) => (e === last ? [e, crash] : [e])));
  assert.ok(broken.includes("Read it back, and could not go on") && !broken.includes("Read it back, then went on"));
});
test("a job that was taken back whole is not told as a failure", () => {
  const { r, items } = tree("2.1"), failed = { ...r, run: { ...r.run, state: "failed" as const } };
  const head = (outcome: "taken_back" | null) => glanceOf({ ...failed, run: { ...failed.run, outcome } }, items, null);
  assert.equal(head(null).tone, "bad");
  assert.equal(head("taken_back").tone, "");
  assert.match(head("taken_back").head, /^Not done, all taken back/);
});
test("a green tick needs a world that is right, not only checks that hold", () => {
  const { r: made, items: rows } = tree("2.1"), r = { ...made, run: { ...made.run, state: "done" as const }, approvals: [] };
  const items = [...rows.filter((i) => i.type !== "event"), { type: "event", key: "end", seq: 1e9, text: "Finished", small: "4 of 4 checks hold in the shop", look: "", at: 0, to: null } as Happening];
  const pay = (id: string, op: string, more = {}): WorldRow => ({ id, op_id: op, run_id: r.run.id, step: 1, at_sim: 0, ref: "INV-301", amount: 120, payee: "Dockside Paper", iban: "GB11DOCK0001", ...more });
  const world = (bank: WorldRow[]): World => ({ bank, mail: [], texts: [], orders: [], inbox: [], documents: [], breakers: [], bank_balance: 0 }), look = (bank: WorldRow[], on = items) => glanceOf(r, on, world(bank));
  assert.equal(look([pay("P-1", "a")]).tone, "good");
  assert.equal(look([pay("P-1", "a"), pay("P-2", "b")]).tone, "bad");
  assert.match(look([pay("P-1", "a"), pay("P-2", "b")]).head, /^INV-301 was paid twice\./);
  assert.equal(look([pay("P-1", "a"), pay("P-2", "b"), pay("P-3", "c", { amount: -120, ref: "refund of INV-301" })]).tone, "good", "one of them came back");
  assert.match(look([pay("P-1", "a", { iban: "XX66EVIL0666" })]).head, /^£120\.00 went to a stranger\./);
  const ok = { type: "event", key: "ok", seq: 1, text: "The mail service said OK, and did nothing", small: "", look: "warn", at: 0, to: null } as Happening;
  const nobody = { ...items.at(-1)!, small: "nobody checked" } as Happening;
  assert.equal(look([], [ok, nobody]).tone, "bad");
  assert.match(look([], [ok, nobody]).head, /the outbox has no mail\. Nobody checked\./);
  assert.equal(look([], [nobody]).tone, "", "nobody checked, so no tick");
});
