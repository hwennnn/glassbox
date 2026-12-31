import { createContext, useContext } from "react";
import { api } from "../api/client.ts";
import type { Snapshot } from "../api/live.ts";
import type { Lab as Catalog, Lesson, RunDetail, SessionRow } from "../api/types.ts";
import type { Details } from "../lib/details.ts";
import type { Route } from "../lib/hooks.ts";
import type { Part, Row, Told } from "../lib/story.ts";
import type { Item } from "../lib/trace.ts";

export type View = "lessons" | "trace" | "explore" | "monitor" | "fleet" | "shop" | "bot" | "playground" | "improve" | "guide" | "stress";
// What is open on the screen but not worth an address. The guide reads it, to know what you have seen.
export type Look = { groups: string[]; cost: boolean; diff: boolean; done: string[]; place: string }; // done: what the improve page has done; place: where the guide points
export type Lab = {
  snap: Snapshot;
  // The public viewer has the finished steps in memory and no operator controls.
  recorded?: boolean;
  route: Route;
  go: (patch: Route, replace?: boolean) => void;
  view: View;
  visit: (view: View) => void; // the newest run, when none is open
  catalog: Catalog | null; // lessons, and what each guard and fault means
  lesson: Lesson | null;
  variant: number;
  run: RunDetail | null; // the run in focus
  rows: Row[]; // its line of steps and events
  items: Item[]; // the same with times and parts, as a tree
  details: Details; // its steps in full, as far as they are read
  told: Told;
  look: Look;
  setLook: (patch: Partial<Look>) => void;
  atSim: number | null; // looking back: the shop as it was at this simulated time. Null means now
  setAt: (sim: number | null) => void;
  act: (say: string, work: () => Promise<unknown>) => Promise<boolean>; // runs an action and shows its error
  playAll: (action: "play" | "pause") => void; // every unfinished run: two runs that race must start together
  startLesson: (lesson: string, variant?: number, guards?: Record<string, boolean>) => Promise<boolean>; // without a variant: the one that goes well
  stopSessions: (rows: SessionRow[]) => Promise<void>;
  openStep: (run: string, step: number, part?: Part) => void;
};
export const LabContext = createContext<Lab | null>(null);
export const useLab = (): Lab => useContext(LabContext)!;
// From a run's number alone to its trace. The run may belong to another lesson than the open one.
export function useTrace() {
  const { go } = useLab();
  return async (run: string, step?: number | string) => {
    const found = await api.run(run).catch(() => null);
    if (found) go({ s: found.run.session_id, run, step: step === undefined ? undefined : String(step), part: undefined, view: "trace", sql: undefined, left: undefined, cmp: undefined });
  };
}
