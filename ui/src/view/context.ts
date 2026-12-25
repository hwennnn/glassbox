import { createContext, useContext } from "react";
import type { Snapshot } from "../api/live.ts";
import type { Lab as Catalog, Lesson, RunDetail, SessionRow } from "../api/types.ts";
import type { Route } from "../lib/hooks.ts";
import type { Part, Row, Told } from "../lib/story.ts";

// What is open on the screen but not worth an address. The guide reads it, to know what you have seen.
export type Look = { groups: string[]; cost: boolean; diff: boolean; done: string[] }; // done: what the improve page has done
export type Lab = {
  snap: Snapshot;
  route: Route;
  go: (patch: Route, replace?: boolean) => void;
  catalog: Catalog | null; // lessons, and what each guard and fault means
  lesson: Lesson | null;
  variant: number;
  run: RunDetail | null; // the run in focus
  rows: Row[]; // its line of steps and events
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
