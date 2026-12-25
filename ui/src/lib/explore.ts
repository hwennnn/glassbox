import type { ExploreBars } from "../api/types.ts";

// The filters of the Explore page. They live in the address as one text, so Back and a reload keep them.
export type Filters = Record<string, string>;
export const read = (text: string | undefined): Filters => Object.fromEntries([...new URLSearchParams(text ?? "")].filter(([, v]) => v));
export const write = (f: Filters): string => new URLSearchParams(Object.entries(f).filter(([, v]) => v)).toString();
export const valuesOf = (f: Filters, key: string): string[] => (f[key] ? f[key].split(",") : []);
export function flip(f: Filters, key: string, value: string): Filters {
  const now = valuesOf(f, key);
  return { ...f, [key]: (now.includes(value) ? now.filter((v) => v !== value) : [...now, value]).join(",") };
}

export const WRONG = "killed,frozen,refused,unknown,check_failed";
// Four questions that somebody asks of a pile of runs. Each is only filters and an order, so it can be changed after.
export const VIEWS: { name: string; about: string; filters: Filters }[] = [
  { name: "All steps", about: "Every step of every run on this computer, the newest first.", filters: {} },
  { name: "What went wrong", about: "A worker died, a call was refused, a check said no, or nobody knew.", filters: { happened: WRONG } },
  { name: "Most expensive", about: "What one step cost, the highest first.", filters: { sort: "cost" } },
  { name: "Cache broke", about: "The start of the prompt had changed or was too old, so it was paid in full again.", filters: { happened: "cache_broke", sort: "cost" } },
  { name: "Done twice?", about: "Tried again, or taken over by another worker. The Shop page shows what really happened.", filters: { happened: "retried,recovered,unknown" } },
];
export const QUICK: { name: string; key: string; value: string }[] = [
  { name: "Went wrong", key: "happened", value: WRONG },
  { name: "Cost over $0.01", key: "cost_over", value: "0.01" },
  { name: "Cache under 50%", key: "cached_under", value: "0.5" },
];

export type Bar = { from: number; to: number; n: number; bad: number; x: number; w: number };
export type Gap = { words: string; x: number; w: number };
export type Chart = { bars: Bar[]; gaps: Gap[]; starts: { t: number; x: number }[]; most: number };
// Bars of equal width, side by side. A long quiet time is cut out of the axis and named where it was.
// x and w are parts of the whole width.
export function layout(h: ExploreBars): Chart {
  const begins: number[] = [], lengths: number[] = [];
  for (const b of h.bars) {
    begins[b.piece] ??= b.from;
    lengths[b.piece] = Math.max(lengths[b.piece] ?? 0, Math.round((b.to - begins[b.piece]!) / h.width));
  }
  const used = lengths.reduce((a, n) => a + n, 0), gap = Math.max(2, used * 0.07);
  // A handful of steps should not become one bar as wide as the screen.
  const all = Math.max(24, used + gap * h.cuts.length);
  const at: number[] = [];
  let x = 0;
  lengths.forEach((n, i) => { at[i] = x; x += n + gap; });
  return {
    bars: h.bars.map((b) => ({ from: b.from, to: b.to, n: b.n, bad: b.bad, x: (at[b.piece]! + Math.round((b.from - begins[b.piece]!) / h.width)) / all, w: 1 / all })),
    gaps: h.cuts.map((c, i) => ({ words: c.words, x: (at[i]! + lengths[i]!) / all, w: gap / all })),
    starts: begins.map((t, i) => ({ t, x: at[i]! / all })),
    most: Math.max(1, ...h.bars.map((b) => b.n)),
  };
}
// What a drag from a to b takes in: whole bars, since half a bar has no number.
export function brushed(chart: Chart, a: number, b: number): { from: number; to: number; n: number } | null {
  const [lo, hi] = a < b ? [a, b] : [b, a], inside = chart.bars.filter((x) => x.x + x.w > lo && x.x < hi);
  return inside.length ? { from: inside[0]!.from, to: inside.at(-1)!.to, n: inside.reduce((s, x) => s + x.n, 0) } : null;
}
