// A job in several runs is over when the job says so, and not when its first run is.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import { run as adapt, type RawRun } from "../src/api/adapt.ts";
import type { LabEvent, RunRow } from "../src/api/types.ts";
import { buildLine } from "../src/lib/story.ts";
import { buildTrace, spansIn } from "../src/lib/trace.ts";
import { offHere } from "../src/lib/ways.ts";
import { nextRun, wholeOf } from "../src/lib/whole.ts";

const run = (id: string, agent: string, state: string) => ({ id, agent, state, parent_run_id: null }) as RunRow;
const event = (type: string, summary = "", at_sim = 0, run_id = "r1") => ({ type, summary, at_sim, run_id }) as LabEvent;

test("three requests are not done after the first one, and the page follows the one that works", () => {
  const runs = (...s: string[]) => s.map((x, i) => run(`r${i + 1}`, "clerk", x)), asleep = runs("done", "parked", "parked");
  assert.deepEqual(wholeOf(asleep, []), { over: false, word: ["1 of 3 done", ""] });
  assert.equal(nextRun(wholeOf(asleep, []), asleep, "r1"), null, "nobody works yet, so nothing moves");
  const awake = runs("done", "running", "parked");
  assert.equal(nextRun(wholeOf(awake, []), awake, "r1"), "r2");
  assert.equal(nextRun(wholeOf(awake, []), awake, "r2"), null, "it still works");
  assert.deepEqual(wholeOf(runs("done", "done", "done"), []), { over: true, word: null });
});
test("between two shifts the job goes on, and its end is told by the job", () => {
  const runs = [run("r1", "worker", "done"), run("r2", "worker", "failed")];
  assert.deepEqual(wholeOf(runs, []), { over: false, word: ["The job goes on", ""] });
  assert.deepEqual(wholeOf(runs, [event("job.done", "job is done. The session says so. Nobody looked")]), { over: true, word: ["Called done", "warn"] });
  assert.deepEqual(wholeOf(runs, [event("job.done", "job is done. The checker looked at every item, and all hold")])!.word, ["Job done", "good"]);
  assert.equal(wholeOf([run("r1", "planner", "cancelled")], [])!.over, true, "you stopped it");
});
test("an alarm is over after its fourth morning, and a single run has no job around it", () => {
  const one = [run("r1", "closer", "done")];
  assert.equal(wholeOf(one, [event("alarm.rang", "", 0)])!.over, false);
  assert.equal(wholeOf(one, [event("alarm.rang", "", 0), event("alarm.rang", "", 3 * 86400)])!.over, true);
  assert.equal(wholeOf(one, [event("alarm.rang", "", 0), event("alarm.rang", "", 3 * 86400, "r2")])!.over, false, "the run of the last ring is not on the page yet");
  assert.equal(wholeOf(one, []), null);
});
test("a protection that you turned off yourself is named, and one of the way itself is not", () => {
  assert.deepEqual(offHere({ journal: false, reconcile: false, evaluator: true }, ["reconcile"]), ["journal"]);
});
test("a worker that asked again for a page did find out", () => {
  const all = JSON.parse(readFileSync(new URL("recorded/lines.json", import.meta.url), "utf8")) as Record<string, { guards: Record<string, boolean>; events: LabEvent[]; runs: Record<string, RawRun> }>;
  const s = all["2.1"]!, r = adapt(Object.values(s.runs)[0]!), last = s.events.findLast((e) => e.type === "phase.result" && e.status === "skipped")!;
  const again = s.events.map((e) => (e === last ? { ...e, status: "ok" as const, summary: "Settled (a read: just asked again). doc_read: DOCUMENT D-2201: Invoice INV-2201" } : e));
  const names = spansIn(buildTrace(r, again, buildLine(r, again, s.guards), s.guards)).map((x) => x.text);
  assert.ok(names.includes("Read it again, then went on") && !names.includes("Could not find out, and went on"), names.join(" | "));
});
