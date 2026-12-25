// What the screen draws. adapt.ts makes these from the server's answers; StepDetail, BotView and
// ImproveView come as they are in docs/ARCHITECTURE.md.
// Times are simulated seconds since 1970 (at_real is real milliseconds).

export type RunState = "ready" | "running" | "parked" | "needs_you" | "done" | "failed" | "cancelled";

export type Variant = { name: string; guards_off: string[]; expect: string; settings: Record<string, unknown> };
export type Lesson = {
  id: string;
  n: number;
  title: string;
  one_line: string;
  page: string; // the lesson page, a file under docs/
  view: "run" | "bot" | "improve";
  look_at: string[];
  variants: Variant[]; // ways to run it: usually once with the guard off, once with it on
  guards: string[]; // the guards this lesson is about
  faults: { point: string; match: Record<string, unknown>; times: number }[]; // already armed when it starts
};
export type Lab = { lessons: Lesson[]; guards: Record<string, string>; faults: [string, string][]; live_model: string | null };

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
  pause_mode: "play" | "paused" | "step" | "phase";
  budget_limit: number;
  budget_reserved: number;
  budget_used: number;
  wake_at: number | null;
  wait_reason: string | null;
  outcome?: "taken_back" | null; // not done, and everything that it did was undone
  config_version: string;
  parent_run_id: string | null;
  forked_at_step: number | null;
  created_at: number;
  settings?: Record<string, unknown>; // of a copy: `overrides`, what was changed in its prompt
};

// `moving`: runs that are neither over nor paused. They can still move the clock that all sessions share.
export type SessionRow = { id: string; lesson: number | null; moving: number; created_at: number };
export type Fault = { id: string; point: string; match: Record<string, unknown> | null; times_left: number };

export type Session = {
  id: string;
  lesson: string;
  guards: Record<string, boolean>;
  model: { mode: "sim" | "live"; name: string };
  clock: { now: number };
  faults: Fault[];
  stopped: boolean;
  settings?: Record<string, unknown>;
  budget_limit?: number | null; // one purse for all runs of the lesson
  workers: { id: string; run_id: string; state: string }[];
  runs: RunRow[];
};

export type LabEvent = {
  seq: number;
  session_id: string;
  run_id: string | null;
  step: number | null;
  type: string;
  actor: string;
  status: PhaseStatus | "info";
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
  phases: { name: string; status: PhaseStatus }[];
  badges: string[];
  cost: number;
  inherited_from: string | null; // a fork's past belongs to the run it came from
};
export type RunDetail = { run: RunRow; worker: { id: string; state: string } | null; approvals: Approval[]; steps: StepSummary[] };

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
  ceiling?: number | null; // above this the oldest steps become a summary
  estimate: number;
  request_ref: string; // the exact bytes that were sent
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
  result_text: string | null;
  how: string | null; // the way out of unknown, if there was one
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
  other_calls: { call_id: string; purpose: string; reply_ref: string | null; tokens: { input: number; cached: number; written: number; output: number } | null; cost: number | null }[]; // a summary, or a call whose answer was lost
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
  plan: string[];
  pinned: { key: string; value: string; origin_event: number | null }[];
  budget: { limit: number; used: number };
  journal: { seq: number; op_id: string; step: number; tool: string | null; phase: string; lease_gen: number }[];
};

export type Approval = {
  id: string;
  run_id: string;
  op_id: string;
  step: number;
  kind: "action" | "outcome" | "question"; // may I do this; did this happen; what should I do
  args: unknown;
  args_hash: string;
  shown_text: string;
  state: "open" | "approved" | "used" | "denied" | "expired" | "landed" | "not_landed" | "answered";
  answer: string | null;
  by: string | null; // "test" in a run of the stress page: there, no person answers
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
  documents: WorldRow[]; // title
  breakers: { service: string; state: string }[];
};

// What keeps the agent in line, for one run. The guards count over the whole session.
export type Cockpit = {
  run_id: string;
  context: {
    window: number; room: number; line: number; keep_steps: number;
    calls: { step: number; tokens: number; layers: Record<string, number> }[];
    squeezes: { id: string; step: number; up_to_step: number; why: string; before: number; after: number | null; gone: { title: string; tokens: number }[]; summary: string; kept: string[] }[];
    refused: { step: number; summary: string }[];
  };
  budget: {
    limit: number; used: number; held: number;
    shared: { limit: number; used: number; held: number } | null; // one purse for all runs of the session
    calls: { step: number; purpose: string; estimate: number; tok_input: number | null; tok_cached: number | null; tok_written: number | null; tok_output: number | null; cost: number | null; answered: boolean }[];
    refused: { step: number; summary: string; shared: boolean; free: number | null; needs: number | null } | null; // shared: the money of all runs was too little
    reserves: boolean; // the worst case is set aside before each call
  };
  guards: { name: string; about: string; on: boolean; without: string; hits: { run_id: string; step: number | null; event_seq: number; what: string }[] }[];
  health: {
    undone: boolean | null; // the job was taken back: true when nothing wrong is left
    state: RunState; worker: { id: string; n: number; state: string; beat_at: number | null } | null; lease_left: number | null; lease_seconds: number;
    wake_at: number | null; wait_reason: string | null; idle_steps: number; idle_limit: number; nudges: number; retries: number; takeovers: number; step: number; max_steps: number;
  };
};

export type Volume = {
  state: "awake" | "asleep" | "lost";
  note: string;
  files: { path: string; bytes: number }[];
  checkpoints: { id: string; at_sim: number; bytes: number; note: string; journal_seq: number }[];
};

export type ControlAction = "play" | "pause" | "step" | "phase" | "cancel" | "kill_worker" | "freeze_worker" | "thaw_worker" | "stop_all" | "start_all";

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
                        checks: { rule: string; ok: boolean; note: string }[]; run_id?: string|null; cost?: number|null }[] };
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
              secret: number;                                                // runs behind secret cases: counted, and not in the examples
              examples: { run_id: string; step: number; event_seq: number; note: string }[] }[];
  cases: { id: string; title: string; cluster_id: string|null; from_run: string|null; from_event: number|null;
           split: "tune"|"held_out"; must_not_fail: boolean; input_ref: string;
           expect: { check: string; words: string }; frozen_at: number }[];      // a held-out case is only "secret 3", with nulls and an empty input_ref, until a change has passed
  candidates: { id: string; title: string; cluster_id: string|null; base: string; version: string;
                level: "remove_step"|"approval"|"check"|"rule_text"|"memory"; diff: string[]; predicts: string;
                state: "draft"|"rejected"|"not_enough_evidence"|"passed"|"canary"|"live"|"rolled_back"|"replaced";
                report: GateReport | null }[];
  versions: { version: string; state: "live"|"canary"|"retired"|"draft"; share: number; from_candidate: string|null; body: unknown;
              runs: number; bad_runs: number }[];
  rollouts: { at: number; action: "canary"|"live"|"rollback"; from: string; to: string; why: string;
              not_undone: string[] }[];                                          // what a rollback leaves in the world
};
export type GateReport = {
  verdict: "pass"|"reject"|"not_enough_evidence"; reasons: string[]; trials: number; plain: string;
  changes?: { name: string; old: unknown; new: unknown; effect: "weaker"|"rule"|"not tried" }[];   // every difference from the live version
  written_until?: number;                                                      // the newest candidate at that time
  notes?: string[]; noise?: number; seed?: number; round?: number; calls?: number; cost?: number;
  splits: { split: "tune"|"held_out"; n: number; base_pass: number; new_pass: number;
            fixed: number; broken: number; diff: number; low: number; high: number; p: number; p_unpaired?: number;
            needed: string }[];
  rows: { case_id: string; title: string; split: "tune"|"held_out"; must_not_fail: boolean;
          base: boolean[]; new: boolean[]; result: "same_pass"|"same_fail"|"fixed"|"broken"|"flaky"; note: string }[];
  counter: { name: string; base: number; new: number; ok: boolean; why: string }[];   // the number that catches a gamed score
};

// One step over all runs, once for each worker that had a hand in it.
export type ExploreRow = {
  id: string; run_id: string; session_id: string; lesson: number | null; agent: string; step: number; worker: string | null;
  start: number; end: number | null; duration: number | null; title: string; says: string | null; detail: string | null;
  kind: string; area: string; tool: string | null; status: string; ended: string; marks: string[];
  tok_in: number; tok_cached: number; tok_written: number; tok_out: number; cached_share: number | null; cost: number; event_seq: number;
};
export type Facet = { value: string | number; title: string; n: number };
export type ExploreBars = { width: number; bars: { from: number; to: number; piece: number; n: number; bad: number }[]; cuts: { from: number; to: number; seconds: number; words: string }[] };
export type Explore = {
  rows: ExploreRow[];
  next: string | null;
  total: { steps: number; whole_steps?: number; whole_bad?: number; runs: number; cost: number; tok_in: number; tok_cached: number; bad: number; cached_share: number | null };
  facets: Record<"happened" | "kind" | "lesson" | "status", Facet[]>;
  histogram: ExploreBars;
};
export type SqlSchema = { views: { name: string; about: string; columns: string[] }[]; questions: { title: string; teaches: string; sql: string }[]; limits: { seconds: number; rows: number } };
export type SqlAnswer = { columns: string[]; rows: (string | number | null)[][]; more: boolean; limit: number; ms: number };
