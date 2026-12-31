// The website and the viewer use the same interpretation of the lab's rows.
import * as adapt from "../api/adapt.ts";
import type { Snapshot } from "../api/live.ts";
import type { Cockpit, LabEvent, Lesson, StepDetail } from "../api/types.ts";
import { endOf, type End } from "./ends.ts";
import { orderOf } from "./guides.ts";

export type Summary = {
  session: Pick<adapt.RawSession, "id" | "lesson" | "guards" | "model" | "clock" | "budget_limit">;
  events: Omit<LabEvent, "at_real" | "payload_ref">[];
  runs: adapt.RawRun[];
  world: adapt.RawWorld;
  guards: Cockpit["guards"];
  notes?: string[];
  judged?: { title: string; state: string }[];
};
export type Recording = { steps: StepDetail[]; texts: Record<string, string>; cockpit: Omit<Cockpit, "guards"> };
export type Example = Lesson & { ends: End[] };

export function snapshot(data: Summary): Snapshot {
  const all = data.runs.map(adapt.run);
  return {
    session: adapt.session({ ...data.session, stopped: false, faults: [], workers: [], runs: all.map((r) => r.run) }),
    runs: Object.fromEntries(all.map((r) => [r.run.id, r])),
    events: data.events.map((e) => ({ ...e, at_real: 0, payload_ref: null })),
    world: adapt.world(data.world),
    link: "recorded", error: null,
  };
}

// Calculated once at site build time, so comparing outcomes never downloads the other traces.
export function outcome(data: Summary): End {
  if (data.judged) {
    return { say: data.judged.map((c) => `“${c.title}” ${c.state.replaceAll("_", " ")}.`).join(" "), ok: data.session.guards.release_gate ?? null };
  }
  const { runs, events, world } = snapshot(data);
  return endOf(data.session.lesson!, { events, runs: Object.values(runs), world, limit: data.session.budget_limit },
    { notes: data.notes?.join("\n") ?? null, improve: null });
}

// Public addresses use the same one-based variant numbers as the lesson command.
export function choose(lessons: Example[], id?: string, number?: string) {
  const lesson = lessons.find((l) => l.id === id) ?? lessons.find((l) => l.n === 2)!;
  const order = orderOf(lesson.n, lesson.variants.length);
  const variant = order.find((i) => String(i + 1) === number) ?? order[0]!;
  return { lesson, variant, order, key: `${lesson.n}-${variant + 1}` };
}
