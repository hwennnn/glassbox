import { call } from "./client.ts";
import type { ExploreBars } from "./types.ts";

export type Sums = { steps: number; cost: number; cost_per_step: number | null; cached_share: number | null; wrong: number; retried: number; taken_over: number; squeezed: number; median: number | null; p95: number | null };
export type MonitorBar = ExploreBars["bars"][number] & { sums: Sums; filter: Record<string, string> };
export type Place = { run_id: string; session_id: string; step: number | null };
export type Numbers = {
  clock: "sim" | "real";
  now: { sim: number; real: number };
  filter: Record<string, string>;
  runs: { value: string; n: number }[];
  calls: number;
  total: Sums;
  halves: [Sums, Sums] | null;
  chart: Omit<ExploreBars, "bars"> & { bars: MonitorBar[] };
  slowest: (Place & { title: string; duration: number })[];
  guards: { guard: string; words: string; n: number }[];
  approvals: (Place & { id: string; kind: string; shown: string; waits_real: number; waits_sim: number })[];
  workers: (Place & { id: string; pid: number; state: string; quiet: number | null; leftover?: boolean; lease: number | null; lease_left: number | null })[];
};
export type Rule = { id: string; before: string; after: string; threshold: number; normal: number; low: number; high: number; grain: number; on: boolean; do: string };
export type Alert = Place & { id: number; rule: string; words: string; state: "fired" | "seen" | "over"; at_real: number; at_sim: number; do: string };
export type RunRow = { run_id: string; session_id: string; lesson: number | null; agent: string; fleet_agent: string | null; goal: string; state: string; step: number; why: string | null; waits_real?: number | null; cost: number };
export type RunList = { need: number; no_worker: number; runs: RunRow[]; all: number };
// need: runs that stand still without a person. fired: alerts that nobody has seen.
export type Alerts = { need: number; fired: number; rules: Rule[]; alerts: Alert[] };
export type Job = { id: string; state: string; step: number; agent: string; came: number; began: number | null };
export type Block = { place: number; worker: string; run_id: string; state: string; note: string | null; begin: number | null; end: number | null };
export type FleetAgent = { agent: string; jobs: number; done: number; wait: number | null; waits: boolean };
export type Earlier = { session_id: string; agents: number; greedy: number; at_most: number; at_real: number; workers: number; added: number; killed: number; stopped: boolean; whole: boolean; mean: number | null; longest: number | null };
export type FleetPage = { fleet: null; earlier: Earlier[]; most: number } | {
  fleet: { session_id: string; agents: number; greedy: number; at_most: number; at_real: number };
  busy: boolean; most: number; until: number;
  places: { n: number; from_real: number; to_real: number | null }[];
  jobs: Job[]; blocks: Block[]; agents: FleetAgent[]; earlier: Earlier[];
};
// The same words as in lab/monitor/stepped.py, for the label on the Explore page.
export const GUARD_WORDS: Record<string, string> = { permission_gate: "A rule stopped a call or asked you", journal: "Read back, not done again", evaluator: "Looked at the world and said no", stuck_detection: "Noticed that nothing moves", budget_reserve: "Refused to spend", circuit_breaker: "Stopped calls to a failing service", lease_fencing: "Refused a late worker" };

const post = (path: string, body: unknown = {}) => call<unknown>(path, { method: "POST", body });
export const watching = {
  numbers: (clock: string, seconds: number) => call<Numbers>(`/api/monitor?clock=${clock}&seconds=${seconds}`),
  runs: () => call<RunList>("/api/monitor/runs"),
  alerts: () => call<Alerts>("/api/alerts"),
  seen: (id: number | "all") => post(`/api/alerts/${id}/seen`),
  rule: (id: string, change: { threshold?: number; on?: boolean }) => call<unknown>(`/api/alerts/rules/${id}`, { method: "PUT", body: change }),
  fleet: () => call<FleetPage>("/api/fleet"),
  startFleet: (agents: number, workers: number, greedy: boolean, at_most: number) => post("/api/fleet", { agents, workers, greedy, at_most }),
  stopFleet: () => post("/api/fleet/stop"),
  limit: (at_most: number) => post("/api/fleet/limit", { at_most }),
  addWorker: () => post("/api/fleet/workers"),
  killWorker: (n: number) => post(`/api/fleet/workers/${n}/kill`),
};
