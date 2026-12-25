// What came out of each lesson the last time it was played. Counted again from the shop's books and the log,
// by the same rules as the end card, so the first page and the lesson can never tell two stories.
import { api } from "../api/client.ts";
import { isOver } from "./derive.ts";
import { endOf, givenHere, type End } from "./ends.ts";
import type { Lesson, RunRow, Session, SessionRow } from "../api/types.ts";

export type Came = { session: string; run: string | undefined; variant: number | null; state: "over" | "waits" | "open"; end: End };
// The lab keeps no name of the way that was picked. The protections that are off and the settings say which it was.
export function wayPlayed(l: Lesson, s: Pick<Session, "guards" | "settings">): number | null {
  const off = Object.keys(s.guards).filter((g) => !s.guards[g]).sort().join();
  const hits = l.variants.flatMap((v, i) => ([...v.guards_off].sort().join() === off && Object.entries(v.settings ?? {}).every(([k, x]) => JSON.stringify(s.settings?.[k]) === JSON.stringify(x)) ? [{ i, n: Object.keys(v.settings ?? {}).length }] : []));
  return hits.sort((a, b) => b.n - a.n)[0]?.i ?? null;
}
export async function cameOf(l: Lesson, row: SessionRow): Promise<Came> {
  const s = await api.session(row.id), variant = wayPlayed(l, s), base = { session: s.id, run: s.runs[0]?.id, variant };
  // A bot never ends: it rests until the next message. So what it did until now counts.
  const rests = (r: { state: string }) => isOver(r as RunRow) || r.state === "needs_you" || (l.view === "bot" && r.state === "parked" && s.runs.some((x) => x.step > 1));
  if (!s.runs.length || !s.runs.every(rests)) return { ...base, state: "open", end: { say: "", ok: null } };
  // Lesson 16 is judged by its verdicts alone, and its many jobs need not be read.
  if (l.n === 16) { const improve = await api.improve(); return { ...base, state: "over", end: endOf(16, { events: [], runs: [], world: null }, { notes: null, improve: { ...improve, candidates: improve.candidates.filter((c) => c.report && givenHere(c.report, s)) } }) }; }
  const [events, world, ...runs] = await Promise.all([api.events(s.id), api.world(s.id), ...s.runs.map((r) => api.run(r.id))]);
  if (runs.some((r) => r.run.state === "needs_you" && r.approvals.some((a) => a.state === "open"))) return { ...base, state: "waits", end: { say: "", ok: null } };
  const facts = { events, world, runs, limit: s.budget_limit ?? null };
  const notes = l.n === 15 ? (await api.bot(s.id, s.runs[0]!.agent)).files.map((f) => f.text).join("\n") : null;
  return { ...base, state: "over", end: endOf(l.n, facts, { notes, improve: null }) };
}
