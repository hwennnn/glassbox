// The line, the chat and the guides, on what the real lab once said (tests/recorded/lines.json: events and runs
// of six lessons, recorded at pace 0). A lesson is named "number.variant", as in lib/guides.ts.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import { run, type RawRun } from "../src/api/adapt.ts";
import type { LabEvent } from "../src/api/types.ts";
import { guideOf, next, ORDER, wayOf, type Seen } from "../src/lib/guides.ts";
import { buildActs, buildLine, fold, star } from "../src/lib/story.ts";

const said = JSON.parse(readFileSync(new URL("recorded/lines.json", import.meta.url), "utf8")) as Record<string, { guards: Record<string, boolean>; events: LabEvent[]; runs: Record<string, RawRun> }>;
const lesson = (name: string, n = 0) => { const s = said[name]!; const r = run(Object.values(s.runs)[n]!); return { r, events: s.events, rows: buildLine(r, s.events, s.guards) }; };
const words = (rows: { text: string; small: string }[]) => rows.map((r) => (r.small ? `${r.text}: ${r.small}` : r.text));

test("a kill with a journal: the line says that nothing was done twice", () => {
  const all = words(lesson("2.1").rows);
  assert.ok(all.some((t) => /^The worker was killed/.test(t)), all.join("\n"));
  assert.ok(all.some((t) => /^A new worker took over: .*(nothing twice|looked in the outbox|same key)/.test(t)), all.join("\n"));
  assert.equal(all.filter((t) => /was killed/.test(t)).length, 2, "two workers died, and each death is one row");
});
test("a kill without a journal: the line says that it was done again", () => {
  assert.ok(words(lesson("2.0").rows).some((t) => /^A new worker took over: nobody had written that it was about to act, so it did the last thing again/.test(t)), words(lesson("2.0").rows).join("\n"));
});
test("a payment that went out twice is a broken rule, in words", () => {
  assert.ok(words(lesson("3.0").rows).some((t) => /was paid 2 times/.test(t)), words(lesson("3.0").rows).join("\n"));
});
test("steps of the same quiet kind are one row, and no step gets lost", () => {
  const { rows, r } = lesson("7.0"), folded = fold(rows);
  assert.ok(folded.some((x) => x.steps.length > 2 && x.text === "Read mails and invoices"));
  assert.deepEqual(folded.flatMap((x) => x.steps.map((s) => s.step)), r.steps.map((s) => s.step));
  assert.ok(words(rows).some((t) => /^Asleep now/.test(t)));
});
test("the chat adds up the payments and never shows a machine name", () => {
  for (const name of Object.keys(said)) for (const a of buildActs(lesson(name).rows)) assert.doesNotMatch(a.text + a.more, /[a-z]+_[a-z]+|\bpence\b|w-\d/, name);
  assert.ok(buildActs(lesson("12.0").rows).some((a) => /^Paid \d+ invoices/.test(a.text) && /£[\d.]+ in all/.test(a.more)));
});
test("said done, and it was not; and a run without money", () => {
  assert.ok(words(lesson("10.1").rows).some((t) => /^It said done, and it was not: one mail to Dockside Paper was asked for, and the outbox has none/.test(t)));
  assert.ok(words(lesson("12.0", 1).rows).some((t) => /^Out of money: the limit was already broken/.test(t)), words(lesson("12.0", 1).rows).join("\n"));
});
test("the step to look at first is the one that crashed", () => {
  const { r } = lesson("2.1");
  assert.match(r.steps.find((s) => s.step === star(r.steps))!.badges.join(), /crash/);
});
const NOTHING: Seen = { events: [], runs: [], world: null, asks: [], over: false, run: 0, step: null, part: "saw", groups: [], cost: false, view: "trace", left: "chat", done: [] };
test("every way through every lesson has a name and a guide of 3 to 6 short lines", () => {
  for (const [n, ways] of Object.entries(ORDER)) for (const v of ways) {
    const tips = guideOf(Number(n), v);
    assert.ok(tips.length >= 3 && tips.length <= 6, `${n}.${v} has ${tips.length}`);
    for (const t of tips) assert.ok(t.say(NOTHING).length <= 100, `too long: ${t.say(NOTHING)}`);
    assert.notEqual(wayOf(Number(n), v, ""), "");
  }
});
test("the guide moves on by itself when the thing is done", () => {
  const { r, events } = lesson("2.1"), tips = guideOf(2, 1);
  const seen: Seen = { events: [], runs: [r], world: null, asks: [], over: false, run: 0, step: null, part: "saw", groups: [], cost: false, view: "trace", left: "chat", done: [] };
  assert.equal(next(tips, 0, seen), 0);
  assert.ok(next(tips, 0, { ...seen, events, asks: r.approvals, over: true }) > 0);
});
