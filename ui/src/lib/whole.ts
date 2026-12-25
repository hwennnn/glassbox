// Some lessons are one job in several runs, one after the other: shifts, requests of the next day, an alarm.
// There the end of a run is not the end of the job. Everything that says "done" asks here first.
import type { LabEvent, RunRow } from "../api/types.ts";
import { isOver } from "./derive.ts";

export type Whole = { over: boolean; word: [string, string] | null }; // word: the state of the job, when the run cannot say it
const SHIFTS = /^(planner|worker|checker)$/;

export function wholeOf(runs: RunRow[], events: LabEvent[]): Whole | null {
  const first = runs[0], ended = runs.length > 0 && runs.every(isOver), stopped = ended && runs.some((r) => r.state === "cancelled");
  if (!first || first.parent_run_id) return null;
  if (SHIFTS.test(first.agent)) {
    const end = events.findLast((e) => /^job\.(done|needs_you)$/.test(e.type));
    if (!end) return { over: stopped, word: stopped ? null : ["The job goes on", ""] };
    return { over: true, word: end.type === "job.needs_you" ? ["Job not done", "bad"] : /Nobody looked/.test(end.summary) ? ["Called done", "warn"] : ["Job done", "good"] };
  }
  const rings = events.filter((e) => e.type === "alarm.rang"), rang = rings.map((e) => e.at_sim);
  if (rang.length) { const over = stopped || (ended && allHere(runs, rings) && Math.max(...rang) >= Math.min(...rang) + 3 * 86400); return { over, word: over ? null : ["The next alarm comes", ""] }; }
  if (first.agent === "clerk" && runs.length > 1) return { over: ended, word: ended ? null : [`${runs.filter(isOver).length} of ${runs.length} done`, ""] };
  return null;
}
// The log can be ahead of the list of runs: an alarm rang, and its run is not on the page yet.
export const allHere = (runs: Pick<RunRow, "id">[], rings: LabEvent[]) => rings.every((e) => runs.some((r) => r.id === e.run_id));
// Where to look when the run on the screen has ended: the run that works now, or the last one when all is over.
export function nextRun(whole: Whole | null, runs: RunRow[], shown: string): string | null {
  const i = runs.findIndex((r) => r.id === shown);
  if (!whole || i < 0 || !isOver(runs[i]!)) return null;
  const later = runs.slice(i + 1), next = later.find((r) => !isOver(r) && r.state !== "parked") ?? (whole.over ? later.at(-1) : undefined);
  return next?.id ?? null;
}
