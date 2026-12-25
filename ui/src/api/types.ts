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

// The bot and improve views, copied from docs/ARCHITECTURE.md.
export type BotView = {
  agent: string; name: string; session_id: string; chat_id: string; run_id: string | null; at_sim: number;
  launch: { prompt_ref: string; sha: string; at: number;                     // built once, never edited
            parts: { title: string; tokens: number; text: string }[] } | null;
  files: { path: string; text: string; sha: string; lines: number; loaded_lines: number;   // on disk now
           changed_by: "owner"|"bot"|"outside"|"put_back"|"tidy_up"|"start"; changed_at: number }[];
  holds: { key: string; title: string; disk_sha: string|null; held_sha: string|null;       // what the model holds
           state: "same"|"stale"|"unknown"; told_by: "launch"|"update"|"own_write"|null; told_at: number|null;
           held_text: string|null }[];
  context_gen: number;                                                       // goes up at each compaction
  next_update: { key: string; title: string; why: string; text: string }[];  // rides in front of the next message
  mailbox: { reader_gen: number;
             mail: { id: string; from: string; type: "message"|"fyi"|"question"|"report"|"answer"|"item"|"wake"; text: string;
                     trust: Trust; state: "queued"|"handed"|"acked"; delivery_id: string|null; times_handed: number;
                     at: number; wakes_at: number|null; because: string }[];
             deliveries: { id: string; reader_gen: number; state: "open"|"acked"; mail_ids: string[]; handed_at: number; times: number }[] };
  sends: { id: string; to: string; text: string; state: "pending"|"accepted"|"rejected"|"unknown"|"silent"; why: string; at: number;
           run_id: string|null; step: number|null }[];
  items: { id: string; title: string; done_means: string; version: number;
           status: "planned"|"working"|"waiting"|"needs_you"|"done"|"cancelled";
           nothing_running: string|null;                                     // the note, computed from facts
           facts: { live_dispatches: string[]; live_triggers: string[] };
           question: { id: string; text: string; options: string[]; asked_at: number } | null;
           events: { id: number; kind: string; actor: string; data: unknown; mail: "owed"|"sent"|null; at: number }[] }[];
  tasks: { id: string; title: string; state: "ready"|"running"|"done"|"failed"; item_id: string|null;
           dispatches: { id: string; attempt: number; worker: string; run_id: string|null;
                         state: "running"|"done"|"failed"|"replaced"; outcome: string|null; at: number; ended_at: number|null }[];
           refused: { dispatch_id: string; why: string; at: number }[] }[];
  triggers: { id: string; kind: "timer"|"event"|"once"|"heartbeat"; title: string; spec: unknown; next_at: number|null;
              state: "on"|"spent"|"off";
              firings: { at: number; outcome: "woke"|"quiet"|"duplicate"|"no_match"; note: string }[] }[];
  memory: { facts: MemoryFact[];
            recalls: { at: number; run_id: string|null; step: number|null; query: string;
                       hits: RecallRow[]; rejected: RecallRow[] }[];
            tidy_ups: { id: string; at: number; state: "draft"|"applied"|"refused"; why: string; diff: string[];
                        checks: { rule: string; ok: boolean; note: string }[] }[] };
};
export type Trust = "owner" | "tool" | "model" | "untrusted";
export type MemoryFact = { id: string; scope: string; key: string; value: string; trust: Trust; source_event: number|null; source: string;
                    valid_from: number; expires_at: number|null; superseded_by: string|null;
                    state: "active"|"superseded"|"disputed"|"quarantined"|"forgotten"; decided_by: string;   // the rule, in words
                    derived_from: string[] };
export type RecallRow = { memory_id: string; key: string; value: string; trust: Trust; score: number;
                   matched: { word: string; weight: number }[]; because: string };

export type ImproveView = {
  clusters: { id: string; title: string; rule: string; count: number; severity: "money"|"wrong"|"waste";
              examples: { run_id: string; step: number; event_seq: number; note: string }[] }[];
  cases: { id: string; title: string; cluster_id: string|null; from_run: string|null; from_event: number|null;
           split: "tune"|"held_out"; must_not_fail: boolean; input_ref: string;
           expect: { check: string; words: string }; frozen_at: number }[];      // held-out cases are listed, not shown to the proposer
  candidates: { id: string; title: string; cluster_id: string|null; base: string; version: string;
                level: "remove_step"|"approval"|"check"|"rule_text"|"memory"; diff: string[]; predicts: string;
                state: "draft"|"rejected"|"not_enough_evidence"|"passed"|"canary"|"live"|"rolled_back";
                report: GateReport | null }[];
  versions: { version: string; state: "live"|"canary"|"retired"|"draft"; share: number; from_candidate: string|null; body: unknown;
              runs: number; bad_runs: number }[];
  rollouts: { at: number; action: "canary"|"live"|"rollback"; from: string; to: string; why: string;
              not_undone: string[] }[];                                          // what a rollback leaves in the world
};
export type GateReport = {
  verdict: "pass"|"reject"|"not_enough_evidence"; reasons: string[]; trials: number; plain: string;
  splits: { split: "tune"|"held_out"; n: number; base_pass: number; new_pass: number;
            fixed: number; broken: number; diff: number; low: number; high: number; p: number;
            needed: string }[];
  rows: { case_id: string; title: string; split: "tune"|"held_out"; must_not_fail: boolean;
          base: boolean[]; new: boolean[]; result: "same_pass"|"same_fail"|"fixed"|"broken"|"flaky"; note: string }[];
  counter: { name: string; base: number; new: number; ok: boolean; why: string }[];   // the number that catches a gamed score
};
