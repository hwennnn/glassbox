import { createContext, useContext } from "react";
import type { Snapshot } from "../api/live.ts";
import type { Lab as Catalog, Lesson, RunDetail, SessionRow } from "../api/types.ts";
import type { Route } from "../lib/hooks.ts";

export type Lab = {
  snap: Snapshot;
  route: Route;
  go: (patch: Route, replace?: boolean) => void;
  catalog: Catalog | null; // lessons, and what each guard and fault means
  lesson: Lesson | null;
  run: RunDetail | null; // the run in focus
  at: number | null; // looking back at this event; null means live
  atSim: number | null; // the simulated time of that event
  setAt: (seq: number | null) => void;
  act: (say: string, work: () => Promise<unknown>) => Promise<boolean>; // runs an action and shows its error
  playAll: (action: "play" | "pause") => void; // every unfinished run: two runs that race must start together
  startLesson: (lesson: string, variant?: number, guards?: Record<string, boolean>) => Promise<boolean>; // without a variant: the first, which goes wrong if any does
  stopSessions: (rows: SessionRow[]) => Promise<void>;
  openStep: (run: string, step: number, tab?: string, session?: string) => void;
};
export const LabContext = createContext<Lab | null>(null);
export const useLab = (): Lab => useContext(LabContext)!;
