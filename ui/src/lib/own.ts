// What stands behind the shelf, the helpers and the plan (lessons 17 to 19), worked out from texts and rows.
import type { WorldRow } from "../api/types.ts";

// The shelf as the model saw it: a line for each skill, or each skill in full. In both the line comes first.
export function shelfOf(text: string): { name: string; line: string }[] {
  const lines = [...text.matchAll(/^- ([a-z-]+): (.*)$/gm)], full = [...text.matchAll(/^SKILL ([a-z-]+)\n(.*)$/gm)];
  return (full.length ? full : lines).map((m) => ({ name: m[1]!, line: m[2]! }));
}

export type Told = string | null; // the note that woke the lead
export type Helper = { id: string; slice: string[]; again: boolean; checked: boolean; lost: boolean; lines: { text: string; contract: string; document: string; words: string; no: string }[] };
// A line is "contract | day | document | the words it rests on". Which lines were refused stands in the note to the lead.
export function digestsOf(runs: { id: string; goal: string; state: string; lines: string[] | null }[], told: Told): Helper[] {
  const checked = /\| E\d+$|^REFUSED|^NOT READ/m.test(told ?? ""), refused = new Map([...(told ?? "").matchAll(/^REFUSED (D-\d+): (.*?)\. Open it/gm)].map((m) => [m[1]!, m[2]!]));
  const slices = runs.map((r) => /contracts: ([^.]*)\./.exec(r.goal)?.[1]?.split(", ") ?? []), same = (a: string[], b: string[]) => a.join() === b.join();
  return runs.map((r, i) => {
    const over = ["done", "failed", "cancelled"].includes(r.state);
    return {
      id: r.id, slice: slices[i]!, again: slices.slice(0, i).some((s) => same(s, slices[i]!)), checked,
      lost: over && !r.lines && !runs.some((x, j) => j !== i && same(slices[j]!, slices[i]!) && (x.lines || !["done", "failed", "cancelled"].includes(x.state))),
      lines: (r.lines ?? []).map((text) => { const [contract = "", , document = "", words = ""] = text.split(" | "); return { text, contract, document, words, no: refused.get(contract) ?? "" }; }),
    };
  });
}

export type Item = { id: string; title: string; moved: boolean; run: string | null; step: number | null; mails: { run: string | null; step: number | null }[]; found: { run: string; step: number; ok: boolean }[] };
// The shop says which are moved, the outbox who wrote to whom, and the checker what it saw.
export function planOf(orders: WorldRow[], mail: WorldRow[], verdicts: { run: string; step: number; lines: string[] }[]): Item[] {
  return orders.map((o) => {
    const moved = o.status === "moved";
    return {
      id: o.id, title: String(o.title ?? ""), moved, run: moved ? o.run_id : null, step: moved ? o.step : null,
      mails: mail.filter((m) => Object.values(m).some((v) => typeof v === "string" && v.includes(o.id))).sort((a, b) => a.at_sim - b.at_sim).map((m) => ({ run: m.run_id, step: m.step })),
      found: verdicts.flatMap((v) => { const l = v.lines.find((x) => x.includes(o.id)); return l ? [{ run: v.run, step: v.step, ok: l.startsWith("PASS") }] : []; }),
    };
  });
}
