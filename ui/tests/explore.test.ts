import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import type { Explore } from "../src/api/types.ts";
import { brushed, flip, layout, read, VIEWS, write } from "../src/lib/explore.ts";

const example = JSON.parse(readFileSync(new URL("../../ui-fixtures/explore.json", import.meta.url), "utf8")) as Explore;

test("filters survive the address bar, and a second click takes one away", () => {
  const f = flip(flip({ q: "D-204 & more" }, "lesson", "2"), "lesson", "5");
  assert.deepEqual(read(write(f)), { q: "D-204 & more", lesson: "2,5" });
  assert.equal(write(flip(flip(f, "lesson", "2"), "lesson", "5")), write({ q: "D-204 & more" }));
  assert.equal(new Set(VIEWS.map((v) => write(v.filters))).size, VIEWS.length);
});

test("bars keep their order, never overlap, and every cut has its own room", () => {
  const c = layout(example.histogram);
  assert.equal(c.bars.reduce((n, b) => n + b.n, 0), example.total.steps);
  assert.equal(c.gaps.length, example.histogram.cuts.length);
  const parts = [...c.bars, ...c.gaps].sort((a, b) => a.x - b.x);
  parts.forEach((p, i) => { if (i) assert.ok(p.x >= parts[i - 1]!.x + parts[i - 1]!.w - 1e-9); });
  assert.ok(parts.at(-1)!.x + parts.at(-1)!.w <= 1 + 1e-9);
});

test("a drag takes in whole bars, in both directions, and an empty place gives nothing", () => {
  const c = layout({ width: 10, bars: [{ from: 0, to: 10, piece: 0, n: 2, bad: 0 }, { from: 30, to: 40, piece: 0, n: 3, bad: 1 }], cuts: [] });
  assert.deepEqual(brushed(c, 0, 1), { from: 0, to: 40, n: 5 });
  assert.deepEqual(brushed(c, 1, c.bars[1]!.x + 0.001), { from: 30, to: 40, n: 3 });
  assert.equal(brushed(c, 0.9, 1), null);
});
