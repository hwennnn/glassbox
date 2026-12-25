// What the app reads from the server. docs/ARCHITECTURE.md is the contract; where it
// names an endpoint without spelling the answer out, this file is the exact shape.
// Times are simulated seconds since 1970 (at_real is real milliseconds).

export type RunState = "ready" | "running" | "parked" | "needs_you" | "done" | "failed" | "cancelled";

export type Lesson = {
  id: string;
  n: number;
  title: string;
  one_line: string;
  view: "run" | "bot" | "improve";
  guards: string[]; // the guards this lesson is about
  faults: { point: string; say: string; match?: Record<string, unknown>; times?: number }[];
  guide: { do: string[]; watch: string[]; off: { guard: string; say: string } | null };
  doc: string | null; // path of the lesson page in the repo
};

export type RunRow = {
  id: string;
  session_id: string;
  agent: string;
  goal: string;
  state: RunState;
  step: number;
  version: number;
  lease_owner: string | null;
  lease_gen: number;
  lease_expires_at: number | null;
  pause_mode: "play" | "pause" | "step" | "phase" | null;
  budget_limit: number;
  budget_reserved: number;
  budget_used: number;
  wake_at: number | null;
  wait_reason: string | null;
  config_version: string;
  parent_run_id: string | null;
  forked_at_step: number | null;
};

export type Fault = { id: string; point: string; match: Record<string, unknown> | null; times_left: number };

export type Session = {
  id: string;
  lesson: string;
  guards: Record<string, boolean>;
  model: { mode: "sim" | "live"; name: string };
  clock: { now: number };
  faults: Fault[];
  stopped: boolean;
  runs: RunRow[];
};

export type LabEvent = {
  seq: number;
  session_id: string;
  run_id: string | null;
  step: number | null;
  type: string;
  actor: string;
  summary: string;
  payload_ref: string | null;
  at_sim: number;
  at_real: number;
};

export type StepSummary = {
  step: number;
  title: string;
  at_sim: number;
  first_seq: number;
  last_seq: number;
  worker: string | null;
  phases: { name: string; status: PhaseStatus }[];
  badges: string[];
  cost: number;
  tokens: number;
};
export type RunDetail = { run: RunRow; steps: StepSummary[] };

export type PhaseStatus = "ok" | "fail" | "skipped" | "unknown";

export type Block = {
  no: number;
  layer: string;
  title: string;
  reason: string;
  origin_event: number | null;
  tokens: number;
  cache: "read" | "write" | "none";
  changed: "same" | "new" | "edited";
  text_ref: string;
};
export type Dropped = { layer: string; title: string; reason: string; origin_event: number | null; tokens: number };

export type StepContext = {
  call_id: string;
  window: number;
  reserved_output: number;
  estimate: number;
  blocks: Block[];
  dropped: Dropped[];
  broke_at_block: number | null;
  broke_why: string | null;
};

export type Op = {
  op_id: string;
  tool: string;
  args: unknown;
  phase: string;
  replayed: boolean;
  result_ref: string | null;
  world_rows: string[];
};

export type StepDetail = {
  run_id: string;
  step: number;
  title: string;
  at_sim: number;
  config_version: string;
  phases: { name: string; event_seq: number; ms_sim: number; status: PhaseStatus; summary: string }[];
  context: StepContext | null;
  call: {
    model: string;
    mode: "sim" | "live";
    reply_ref: string;
    tokens: { input: number; cached: number; written: number; output: number };
    cost: number;
  } | null;
  why: {
    rules_matched: { id: string; text: string; from_block: number }[];
    policy: { rule: string; verdict: "allow" | "deny" | "ask"; because: string }[];
    alternatives: { action: string; rejected_because: string }[];
  };
  ops: Op[];
  saved: { table: string; key: string; before: unknown; after: unknown }[];
  concepts: { id: string; title: string; one_line: string; doc: string; code: string }[];
};

export type RunStateAt = {
  at: number;
  plan: { text: string; state: "todo" | "doing" | "done" | "blocked" }[];
  pinned: { key: string; value: string; origin_event: number | null }[];
  budget: { limit: number; reserved: number; used: number };
  journal: { seq: number; op_id: string; step: number; tool: string; phase: string; lease_gen: number }[];
};

export type Approval = {
  id: string;
  run_id: string;
  op_id: string;
  step: number;
  args: unknown;
  args_hash: string;
  shown_text: string;
  state: "waiting" | "approved" | "denied" | "expired" | "used";
  expires_at: number | null;
  at_sim: number;
};

// Every world row names the operation that made it, or null when it was there from the start.
export type WorldRow = {
  id: string;
  op_id: string | null;
  run_id: string | null;
  step: number | null;
  at_sim: number;
  [field: string]: unknown;
};
export type World = {
  bank_balance: number | null;
  bank: WorldRow[]; // payee, amount, ref
  mail: WorldRow[]; // to, subject, ref
  texts: WorldRow[]; // to, text
  orders: WorldRow[]; // title, status, version
  inbox: WorldRow[]; // from, subject, trust
  documents: WorldRow[]; // title, trust
};

export type Volume = {
  state: "awake" | "asleep";
  files: { path: string; bytes: number; at_sim: number }[];
  checkpoints: { id: string; at_sim: number; bytes: number; note: string }[];
  text?: string; // when ?path= was given
};

export type ControlAction =
  | "play" | "pause" | "step" | "phase" | "cancel" | "kill_worker" | "freeze_worker" | "stop_all";

export type BotFile = { path: string; disk: string; held: string | null; disk_hash: string; held_hash: string | null; told_at: number | null };
export type Bot = {
  agent: string;
  run_id: string | null;
  files: BotFile[]; // what is on disk beside what the model was told (its receipts)
  items: { id: string; title: string; done_means: string; status: string; version: number; warning: string | null }[];
  mailbox: { id: string; from_addr: string; to_addr: string; type: string; text: string; state: string; delivery_id: string | null; lease_gen: number | null; at: number }[];
  tasks: { id: string; title: string; state: string; dispatches: { id: string; worker: string; state: string; outcome: string | null; at: number }[] }[];
  triggers: { id: string; kind: string; say: string; next_at: number | null; state: string }[];
};

export type GateReport = {
  verdict: "pass" | "blocked" | "not_enough_evidence";
  because: string;
  splits: { split: string; cases: number; old_pass: number; new_pass: number; diff: number; low: number; high: number }[];
  cases: { id: string; title: string; split: string; must_not_fail: boolean; old: string; new: string }[];
};
export type Improve = {
  clusters: { id: string; title: string; count: number; steps: { run_id: string; step: number }[]; case_ids: string[] }[];
  cases: { id: string; title: string; split: string; must_not_fail: boolean; frozen_at: number | null; from_run: string | null; from_step: number | null; expect: string }[];
  candidates: { id: string; title: string; base_config: string; kind: string; diff: string; state: string; report: GateReport | null }[];
  versions: { version: string; state: string; note: string; at: number; share: number }[];
  not_undone: { version: string; what: string }[]; // a roll back does not take these back
};
