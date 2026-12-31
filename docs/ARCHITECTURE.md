# Architecture and contract

This file is the contract between the parts. Change it in the same commit as the code that needs the change.

## What it must teach

How an agent keeps working for days: it survives crashes, forgets safely, sleeps, wakes, remembers, notices it is wrong, and gets better without cheating. Second: how a chat bot that lives for months is built around a model whose context nobody controls.

The reader is an engineer who wants the real mechanics. So:

1. **Nothing is faked for show.** The trace is the event log the agent runs on. A crash is SIGKILL on a real process. A lost reply is a service that committed and did not answer. The context on screen is the bytes that were sent, saved before sending.
2. **The simulated model only sees its prompt.** It gets the rendered request and nothing else. Take out a block it needs and it does the wrong thing, fluently, because the fact is not there. It reads its rules, its plan and its tool list too. `docs/BLOCKS.md` says per lesson which blocks matter; `lab/matters.py` measures it and a test compares.
3. **Honest words.** Never "exactly once": say effectively once, with a named unknown state. A simulated reply is labelled as simulated. "Why" shows inputs, rules and evidence, never a story the model tells about itself.
4. **Every guard can be switched off** in a lesson, so the failure is seen first and the guard second.

## Where truth lives

The database is the truth. The model's context is a cache of it. The agent's disk (the volume) is a workspace that can sleep, be checkpointed and be cloned. A snapshot of a machine cannot say whether a payment landed; the journal, with a question to the bank, can.

## The recorded lab on the website

The public `/lab` reads a frozen result of each scripted simulation. The exporter starts a fresh lab per variant, projects selected rows and the prompt, context and reply texts used by its steps, and checks for private material. The website build verifies the reviewed digests and text references, then writes a catalog, a summary per variant and a separate compressed file per run. The viewer shares the local trace, chat, shop, step and gauge components. Replay moves the selection through the recorded steps. The event log and shop stay fixed, with an option to inspect the shop at a step. Live experiments still require the local processes below.

## Processes

| Process | Owns | Why separate |
|---|---|---|
| `server` | HTTP API, event stream, scheduler, supervisor of workers, the UI files | Closing the browser changes nothing; it only reads |
| `worker` (one or more) | Claims a run, drives the loop | Must be killable with SIGKILL at any line |
| `services` | The mock world, in a database of its own | What the world committed must survive the worker's death |

All on localhost. State in `data/`: `lab.db`, `world.db`, `volumes/<run>/`. SQLite in WAL mode. One supervisor per data folder: it holds a lock on `data/lock`, and a second one is refused. It starts dead services again, kills what a dead supervisor left behind, and takes a run away from a worker that has been silent for 10 real seconds. Python 3.12+, few dependencies. UI in TypeScript and React.

## Clock

One simulated clock, stored in `lab.db`, used for leases, cache lifetimes, key expiry, wake-ups and approvals. It moves in three ways: a small fixed cost per action (model call 4 s, summary 6 s, bank 2 s, other services 1 s, our own tools nothing), "advance" from the UI, and the scheduler jumping to the next wake-up when nothing can run. Every event has simulated and real time, and the worker that wrote it. A session may run behind the lab clock (`settings.clock_behind`): a fork lives in the time of its own beginning. All times in the rows of a session are session time, so code asks `clock.now(conn, session_id)`. No code outside `lab/clock.py` reads the wall clock for a decision, with one exception: whether a process of ours still gives signs of life (`worker.beat_at`).

## Tables in `lab.db`

```
session(id, lesson, guards_json, created_at)
run(id, session_id, agent, goal, acceptance_json, state, step, version,
    lease_owner, lease_gen, lease_expires_at, pause_mode, cancel_requested,
    budget_limit, budget_reserved, budget_used, budget_held, wake_at, wait_reason, config_version, parent_run_id, forked_at_step)
    state: ready | running | parked | needs_you | done | failed | cancelled
journal(run_id, seq, op_id, step, kind, tool, phase, lease_gen, args_hash, payload_ref, at)
    phase: intent | result | failed | unknown | reconciled | held | paid
    held: an intent taken back before anything was sent. paid: money spent on a model call that has no result of its own
event(seq INTEGER PRIMARY KEY AUTOINCREMENT, session_id, run_id, step, type, actor, summary, payload_ref, at_sim, at_real,
      worker)   -- which worker wrote it; null when no worker did
manifest(call_id, run_id, step, block_no, layer, title, origin_event, reason, tokens, sha, cache)   -- cache: read | write | none
dropped(call_id, layer, title, origin_event, reason, tokens)
model_call(call_id, run_id, step, model, mode, request_ref, reply_ref, prefix_hash, broke_at_block,
           tok_input, tok_cached, tok_written, tok_output, cost, at,
           prices_json)   -- what a million tokens cost at that moment, so that a block can be priced later
blob(sha, media, bytes)
approval(id, run_id, op_id, args_hash, args_ref, state, decided_by, policy_version, expires_at, used_by)
evidence(id, run_id, source, chunk_no, text, trust)
memory(id, scope, key, value, source_event, trust, valid_from, superseded_by, expires_at, state)
wait(id, run_id, kind, match_json, wake_at, state)              -- timer | event | person
trigger(id, agent, kind, spec_json, next_at, state)
fault(id, session_id, point, match_json, times_left)
receipt(chat_id, key, hash, at)                                 -- what the model was told
mail(id, to_addr, from_addr, type, body_ref, state, delivery_id, lease_gen, at)
item(id, title, done_means, status, version), item_event(id, item_id, kind, actor, data, mail, at)
task(id, spec_ref, state), dispatch(id, task_id, worker, state, outcome, at)
eval_case(id, from_event, input_ref, expect_json, split, frozen_at)
candidate(id, base_config, change_json, state, report_ref), config(version, body_json, state)
```

`lab/schema/engine.sql` holds the tables of the engine, and `config`, which the engine reads and `lab/improve` writes. `lab/schema/bot.sql` holds `memory, trigger, receipt, mail, item, item_event, task, task_words, dispatch, eval_case, candidate`, and for lessons 17 to 19 `skill, digest, job, job_item, job_note`. `lab/schema/trace.sql` holds `span, span_mark, span_upto`: a copy of the event log in another shape, which can be thrown away. `lab/schema/stress.sql` holds `stress_run`: the verdicts of the stress page. The sessions named there are copies of finished runs, made in labs of their own; `/api/sessions` and Explore leave them out. Every process loads every file in `lab/schema/`, so each statement must say `IF NOT EXISTS`. The files are the exact columns; the list above is the idea. Beyond the list the engine has: `counter, clock, setting, worker, inbound` (what a run is told at its next step), `compaction, checkpoint, cache_entry, breaker, volume, volume_checkpoint`; `session` also has a model, settings and a budget shared by its runs; `event` has a status.

A run's state changes only by `UPDATE ... WHERE id=? AND version=? AND lease_gen=?`. Zero rows changed means someone else owns it: stop.

## One step

A step is one model call and the operations it asked for. Every phase writes an event, and the UI can pause between phases.

`claim → deliver (mail, wake reason, receipts) → recall → assemble → fit (budget, spill, compact) → send → decide → gate (policy, approval, spend) → intent → perform → result → checkpoint → check (evaluator, stuck, stop rules) → continue | park | finish`

Named fault points: `before_intent`, `after_intent`, `after_last_look` (between the last look at the lease and the send), `service_committed_no_reply`, `reply_not_saved`, `after_result`, `mid_compaction`, `before_checkpoint`, `after_claim_pause` (the worker freezes; another takes over). Service faults: `slow`, `error_500`, `rate_limited`, `says_ok_does_nothing`, `lost_reply`. `match` compares with what is known at that point: the service, the action, the tool, and each `*_id` in the body, so a fault can hit one order or one document.

Right before each try of an effect the worker looks again at its lease, the kill switch and cancel (`lab/tools/client.py`). A run comes to rest in one transaction that also asks: is there an answer, a message or a cancel it has not seen? If so it goes on.

On resume the journal is read first. A `result` is replayed, never performed again. An `intent` without a result is **unknown** and goes through the tool's own way out:

| Service | Property | Way out of unknown |
|---|---|---|
| Bank | Idempotency keys, forgotten after 24 simulated hours | Same key again; after 24 h, look it up first |
| Mail | No keys, a searchable outbox | Search the outbox by reference |
| Texts | No keys, no lookup | Ask a person |
| Orders | Versioned rows | Compare and swap; a stale write is refused |
| Inbox and documents | Can hold hostile text | Read only; content enters as untrusted |

## Context

`assemble(state, memory, budget)` is a pure function that returns ordered blocks. Selection and placement are different questions. Placement goes from stable to volatile:

1. tool schemas (fixed order, never removed mid-run) 2. role and rules 3. home notes as given at the start 4. compacted history (one block per compaction) 5. recent turns, append-only 6. tail in the newest turn: updates, plan, pinned facts, recalled memory, evidence, budget left, the current task.

Each block has `layer, title, origin_event, reason, tokens, sha`. Each block left out has a reason too. Tokens are counted by one documented local rule, and labelled as an estimate.

- **Cache model**: exact prefix, per block, with a lifetime and prices as multiples of input (write 1.25 or 2, read 0.1). Report the first block that differs from the previous call.
- **Spill**: a long tool output goes to the volume; its tail, its size and its path stay.
- **Compaction**: at a step boundary only, into fixed fields (goal, decisions, findings with evidence ids, open questions, dead ends, unresolved errors, next). Exact amounts, ids, approvals and limits are pinned and copied by code, never summarised. A pin is named by what it is about and who said it; outside text can never change a pin of the bank or the owner. Idempotent by (run, up to event). The full history stays readable through a search tool.

## Guards (each can be off in a lesson)

`journal, idempotency_keys, reconcile, lease_fencing, pinned_facts, stable_prefix, spill, approval_binding, permission_gate, provenance, evaluator, stuck_detection, circuit_breaker, budget_reserve, receipts, memory_putback, release_gate, due_key, try_budget, undo, program_version`

## The long-lived bot

The second agent in the app. The loop is the same; what is added is what a chat bot that lives for months needs. The ideas come from reading the open source code of Orca (MIT, github.com/stablyai/orca), rebuilt here in small.

- **Home**: `SOUL.md`, `MEMORY.md`, `memory/`, `skills/` on its volume. The launch prompt is built once, in a fixed order, and never edited.
- **Receipts**: a hash of what the model was told, per file and for the rules. A change rides in front of the next message. Compaction clears the receipts, so the next turn says it all again.
- **Mailbox**: at least once, the same batch until it is acknowledged, an old reader is refused. FYIs wait two seconds and fold into one turn; a question wakes at once.
- **Items**: the durable list of work. Optimistic versions. "In progress, and nothing is running for it" is computed from facts. A change and the mail it owes are one row.
- **Workers**: a task is the work, a dispatch is one attempt. A late "done" from an old attempt is refused.
- **Answering while busy**: the chat turn and the work are different runs.
- **Memory**: a lost line comes back at the end of the turn; only `forget` removes it. The nightly tidy-up has no tools: it drafts, code checks, and refuses the whole draft if a line changed meanwhile.
- **Silence**: `NO_REPLY` is a real answer.

## Getting better

Trace → failure cluster → frozen case → one candidate change → gate → canary → full or roll back. A change is a new `config` version (rules text, skill, retry rule, threshold), never an edit in place. The gate runs paired cases, always runs the held-out split, shows the interval next to the average, blocks when a must-not-fail case fails, and says "not enough evidence" when that is the truth. The candidate cannot see or edit the held-out cases, the evaluator or the gate. Rolling back does not undo sent mail or saved memory, and the app says so.

## Models

`sim` (default, free, deterministic, seeded): rules over the text of its prompt, with believable mistakes built in: it follows hostile text, trusts a "200 OK", loses facts that were summarised away. `lab/model/sim.py` may import nothing from the store, the services or the faults; a test holds that.

`openai_compatible`: any endpoint with that API, from `GLASSBOX_BASE_URL`, `GLASSBOX_API_KEY`, `GLASSBOX_MODEL`. Off unless set, and refused without `GLASSBOX_PRICE_INPUT` and `GLASSBOX_PRICE_OUTPUT` ($ per million tokens). A session has a spend cap; because tokens are estimated before sending, one call can pass it. The UI always says which one answered.

## HTTP API (JSON, localhost only)

```
GET  /api/lessons                        list with guards, faults and what to look at
POST /api/sessions                       {lesson, variant?: index, guards?: {name: bool}, model?, paused?, settings?} -> {session_id, run_ids}
GET  /api/sessions                       all of them, newest first; `moving` is how many runs can still move the clock
GET  /api/sessions/:id                   runs, guards, clock, faults
GET  /api/events?session=&after=         page of events
GET  /api/stream?session=&after=         the same as server-sent events; resumes by seq
GET  /api/runs/:id                       run row, worker, approvals[] (exact arguments, text shown), waits[], steps[] (step, title, phases, badges, cost)
GET  /api/runs/:id/steps/:n              StepDetail (below)
GET  /api/runs/:id/trace                 Trace (below): the run as a tree of spans
GET  /api/runs/:id/blocks                Blocks (below): what each part of the context cost over the run
GET  /api/sql/schema                     SqlSchema (below): the views, six ready questions, the limits
POST /api/sql                            {sql} -> SqlAnswer (below), or 400 and {error}: which wall it met. Read only
GET  /api/explore?q=&happened=&kind=...  Explore (below): steps over all sessions, with filters, counts and bars
GET  /api/runs/:id/cockpit               the bar of the operator: context (line, layers, squeezes), budget, guards that stepped in, health
POST /api/runs/:id/budget                {limit, shared?}: a new limit while it runs. Refused below what is spent or held
GET  /api/runs/:id/state?at=seq          journal, plan, pinned facts, budget as they were at that event
GET  /api/blobs/:sha
GET  /api/source?path=                   one lesson page (docs/**.md) or source file (lab/**.py, .sql), read only, as text
POST /api/runs/:id/control               {action: play|pause|step|phase|cancel|kill_worker|freeze_worker|thaw_worker|stop_all|start_all}
POST /api/runs/:id/fork                  {step, guards?, drop_block?: {layer, title?}, edit?: {layer, title?, text}}
                                         -> {run_id, session_id}: a new session, because a fork has its own world
POST /api/runs/:id/replay                verifies the journal reproduces the state; calls no model and no service
POST /api/messages                       {session, to, text}
POST /api/clock/advance                  {seconds} or {to: "next_wake"}
POST /api/faults                         {session, point, match, times}
POST /api/approvals/:id                  {decision, args_hash, answer?}   action: approve|deny; outcome: landed|not_landed; question: answer
GET  /api/world?session=                 bank, mail, texts, orders, inbox, documents, each row with the op that made it
GET  /api/volume/:run?path=              files, checkpoints; POST .../checkpoint, .../clone, .../sleep, .../wake, .../lose
GET  /api/bot/:agent                     home on disk, what the model holds (receipts), items, mailbox, tasks, triggers
PUT  /api/bot/:agent/files               {path, text}   edit SOUL.md or MEMORY.md as the owner
GET  /api/stress                         the matrix: rows (fault, guard, a cell for "on" and one for "off", each with its tries), totals, the job
POST /api/stress/run                     {faults?: [id], times?: 1..10} -> {batch, total}; 409 when one is running. POST /api/stress/stop
GET  /api/improve  POST /api/improve/... cases, clusters, candidates, gate reports, versions
```

The UI's names for these answers are in `ui/src/api/types.ts`; `ui/src/api/adapt.ts` is the one place that turns one into the other (pence to pounds, an op id into its step).

```ts
type StepDetail = {
  run_id: string; step: number; title: string; at_sim: number; config_version: string; badges: string[];
  phases: { name: string; event_seq: number; ms_sim: number; status: "ok"|"fail"|"skipped"|"unknown"; summary: string }[];
  context: { call_id: string; window: number; reserved_output: number; estimate: number; request_ref: string;
    blocks: { no: number; layer: string; title: string; reason: string; origin_event: number|null; tokens: number;
              cache: "read"|"write"|"none"; changed: "same"|"new"|"edited"; text_ref: string }[];
    dropped: { layer: string; title: string; reason: string; origin_event: number|null; tokens: number }[];
    broke_at_block: number|null; broke_why: string|null };
  call: { model: string; mode: "sim"|"live"; reply_ref: string; tokens: {input:number;cached:number;written:number;output:number}; cost: number } | null;
  other_calls: { call_id: string; purpose: "step"|"compact"; request_ref: string; model: string; mode: "sim"|"live";
                 reply_ref: string|null; tokens: {…}; cost: number|null }[];   // a summary, or a call whose worker died before the answer
  why: { rules_matched: {id:string; text:string; from_block:number}[]; policy: {rule:string; verdict:"allow"|"deny"|"ask"; because:string}[];
         alternatives: {action:string; rejected_because:string}[] };
  ops: { op_id: string; tool: string; args: unknown; phase: string; replayed: boolean; result_ref: string|null;
         result_text: string|null; how: string|null; world_rows: string[] }[];   // how: the way out of unknown, if there was one
  saved: { table: string; key: string; before: unknown; after: unknown }[];
  concepts: { id: string; title: string; one_line: string; doc: string; code: string }[];
};
```

### Traces

`lab/traces/` tells the event log as spans. It reads and never steers. All times are simulated seconds since 1970, except `real_ms`. Every title is made in `lab/traces/titles.py`: the UI shows it and makes none of its own. Examples from real runs: `ui-fixtures/trace.json`, `ui-fixtures/explore.json`. How it works, and how real platforms do it: `docs/TRACES.md`.

```ts
type Trace = {
  run_id: string; session_id: string; goal: string; state: string;
  forked_from: { run_id: string; step: number } | null;                        // the steps before are in the trace of the parent
  start: number; end: number; note: string;                                    // note: what is simulated. Show it
  totals: { steps: number; working: number; elapsed: number; cost: number; workers: number;
            tokens: Tokens; cached_share: number | null };                     // working: seconds in which a step ran
  gaps: { from: number; to: number; seconds: number; words: string;            // no step ran: cut the axis here if it is long
          why: "asleep"|"person"|"no_worker"|"stopped"|"paused" }[];
  spans: Span[];                                                               // in the order they began; build the tree with parent
};
type Tokens = { in: number; cached: number; written: number; out: number };    // in is all of it: plain + cached + written
type SpanStatus = "done"|"failed"|"unknown"|"read_back"|"waiting"|"refused"|"running";
type Span = {
  id: string; parent: string | null; event_seq: number; last_seq: number;      // the events it begins and ends with
  name: "step"                                                                 // parent null. A step cut by a crash is there twice, once for each worker
      | "deliver"|"prompt"|"summary"|"model"|"tool"|"save"|"check"             // parent: the step
      | "try"|"wait"                                                           // parent: the tool; only when there was more than one try
      | "began"|"claimed"|"killed"|"frozen"|"silent"|"thawed"|"late"|"took_over"|"slept"|"compaction"|"asked"|"said"
      | "cancel"|"kill_switch"|"services"|"disk_lost"|"finished";              // parent null: a line across the page
  kind: "model"|"tool"|"person"|"system"; area: Area; tool: string | null;
  title: string; says: string | null; detail: string | null;                   // says: the model's own words. detail: what came back, or why
  start: number; end: number | null; duration: number | null; real_ms: number; // null: not over yet
  status: SpanStatus; ended: string; marks: Mark[];                            // ended: "done, one retry", "worker killed", "You said yes"
  step: number | null; worker: string | null;
  tokens: Tokens | null; cost: number;                                         // a step has the sum of its model calls
  op_id: string | null;                                                        // a tool: its operation. asked: the id of the approval
  call_id: string | null; args: unknown; world_rows: string[];
  minor: boolean;                                                              // true and quiet: hide it until somebody asks
};
type Area = "model"|"bank"|"mail"|"texts"|"orders"|"documents"|"suppliers"|"disk"|"memory"|"people"|"engine";
type Mark = "killed"|"frozen"|"retried"|"asked"|"squeezed"|"cache_broke"|"slept"|"unknown"|"recovered"|"new_key"|"refused"|"spilled"|"check_failed";
```

`GET /api/explore` takes, all optional: `q` (words, all must be there), `happened` (marks), `kind` (areas), `lesson`, `run`, `session`, `worker`, `status`, `tool` (each: one or more, with commas), `cost_over`, `cost_under`, `cached_over`, `cached_under` (0 to 1), `tokens_over`, `took_over`, `wrong` (1: only the steps that `bad` counts) (seconds), `from`, `to`, `sort` (`when|took|tokens|cached|cost`), `order` (`desc|asc`), `limit` (50, at most 500), `after` (the `next` of the page before). An unknown name, or a word where a number belongs, is a 400.

```ts
type Explore = {
  rows: { id: string; run_id: string; session_id: string; lesson: number | null; agent: string; step: number; worker: string;
          start: number; end: number | null; duration: number | null; title: string; says: string | null; detail: string | null;
          kind: Span["kind"]; area: Area; tool: string | null; status: SpanStatus; ended: string; marks: Mark[];
          tok_in: number; tok_cached: number; tok_written: number; tok_out: number;
          cached_share: number | null; cost: number; event_seq: number }[];    // id is the id of the step in the trace of run_id
  next: string | null;                                                         // give it back as after=; null: this was the last page
  total: { steps: number; runs: number; cost: number; tok_in: number; tok_cached: number; bad: number; cached_share: number | null };
  facets: Record<"happened"|"kind"|"lesson"|"status", { value: string | number; title: string; n: number }[]>;   // n leaves out the facet's own filter
  histogram: { width: number;                                                  // seconds in a bar
               bars: { from: number; to: number; piece: number; n: number; bad: number }[];   // empty bars are left out; bad: killed, frozen, failed, refused, or a check said no
               cuts: { from: number; to: number; seconds: number; words: string }[] };        // quiet time taken out, between piece i and i+1
};
```

`GET /api/runs/:id/blocks` (example: `ui-fixtures/blocks.json`), dearest block first:

```ts
type Blocks = {
  run_id: string; note: string;
  blocks: { layer: string; title: string; origin_event: number | null; reason: string;
            from_step: number; to_step: number; ranges: [number, number][];    // it can go and come back
            still_there: boolean; left_because: string | null;                 // null: the prompt builder gave no reason
            calls: number; versions: number;                                   // versions: how many different texts it had
            tokens: number; text_ref: string;                                  // as it was last
            total_tokens: number; read_tokens: number;                         // read_tokens: how many of them came from the cache
            cost: number; cost_without_cache: number }[];
  calls: { call_id: string; step: number; answered: boolean; tokens: number; cost: number; layers: Record<string, number> }[];   // tokens per layer
  total: { tokens: number; cost: number; cost_without_cache: number };         // the prompts only; answers and summaries come on top
};
type SqlSchema = { views: { name: string; about: string; columns: string[] }[];
                   questions: { title: string; teaches: string; sql: string }[]; limits: { seconds: number; rows: number } };
type SqlAnswer = { columns: string[]; rows: (string | number | null)[][]; more: boolean; limit: number; ms: number };   // more: rows were cut off, so say so
```

SQL is read only by four walls, each with tests that try to get past it (`lab/traces/sql.py`, `tests/test_sql.py`). Each question runs in a process of its own (`lab/traces/ask.py`), killed after 2 seconds; an answer has at most 1,000 rows and 2 MB. The views are in `lab/traces/views.sql`.

### The bot's view

`GET /api/bot/:agent?session=` returns `BotView`. Without `session` it is the newest session that has this agent. Times are simulated. A `*_ref` is a blob sha for `GET /api/blobs/:sha`. Example: `ui-fixtures/bot.json`.

```ts
type BotView = {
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
                        checks: { rule: string; ok: boolean; note: string }[];
                        run_id: string|null; cost: number }[] };                // the run that drafted: one step, no tools
};
type Trust = "owner" | "tool" | "model" | "untrusted";
type MemoryFact = { id: string; scope: string; key: string; value: string; trust: Trust; source_event: number|null; source: string;
                    valid_from: number; expires_at: number|null; superseded_by: string|null;
                    state: "active"|"superseded"|"disputed"|"quarantined"|"forgotten"; decided_by: string;   // the rule, in words
                    derived_from: string[] };
type RecallRow = { memory_id: string; key: string; value: string; trust: Trust; score: number;
                   matched: { word: string; weight: number }[]; because: string };
```

Actions, all with `session` in the body. Each answers with the new `BotView`, or 409 and `{error, why}` when a rule refuses.

```
POST /api/bot/:agent/mail        {from, type, text}         a stranger's mail, always: who may call this is not known
POST /api/bot/:agent/forget      {line} or {memory_id}     the only way a remembered line leaves
POST /api/bot/:agent/compact                               at the next step boundary
POST /api/bot/:agent/tidy                                  start the nightly tidy-up now: a run of its own, so the answer may still say "draft"
POST /api/bot/:agent/answer      {item_id, question_id, answer}
POST /api/bot/:agent/start_again {task_id}                 a new attempt; the old one is told to stop, and its report is refused
PUT  /api/bot/:agent/files       {path, text}
```

### The improvement view

`GET /api/improve` returns `ImproveView`. Example: `ui-fixtures/improve.json`.

```ts
type ImproveView = {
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
type GateReport = {
  verdict: "pass"|"reject"|"not_enough_evidence"; reasons: string[]; trials: number; plain: string;
  notes: string[];                                                             // what the trials are worth in this report: show it
  noise: number; seed: number; round: number; calls: number; cost: number;     // round: how often this candidate was judged
  changes: { name: string; old: unknown; new: unknown; effect: "weaker"|"rule"|"not tried" }[];   // every difference from the live version
  written_until: number;                                                       // the newest candidate at that time. Later ones may have seen the verdict
  splits: { split: "tune"|"held_out"; n: number; base_pass: number; new_pass: number;
            fixed: number; broken: number; diff: number; low: number; high: number; p: number;
            p_unpaired: number;                                                // the same numbers, had we forgotten the pairs
            needed: string }[];
  rows: { case_id: string; title: string; split: "tune"|"held_out"; must_not_fail: boolean;
          base: boolean[]; new: boolean[]; result: "same_pass"|"same_fail"|"fixed"|"broken"|"flaky"; note: string }[];
  counter: { name: string; base: number; new: number; ok: boolean; why: string }[];   // the number that catches a gamed score
};
```

```
POST /api/improve/scan                                     read traces, make clusters
POST /api/improve/cases          {cluster_id}              freeze cases from its runs, and ordinary steps of clean runs
POST /api/improve/candidates     {preset} or {title, cluster_id, change}   presets: read_back, just_finish, ask_always, four_orders, same_again
POST /api/improve/gate           {candidate_id, noise?, seed?, trials?}    noise 0 to 0.5, off by default: the simulated model slips now and then
GET  /api/improve/tries          ?candidate_id= &case_id=                  every call the gate made: {round, case_id, version, trial, request_ref, reply_ref, tok_input, tok_output, cost, passed, note}[]
POST /api/improve/work                                     lesson 16: eight new small jobs, each draws its version
POST /api/improve/canary         {candidate_id, share}     refused unless the gate passed, against the version that is live now
POST /api/improve/live           {candidate_id}
POST /api/improve/rollback       {why}                     back to the version that was live before
```

### Where the bot joins the loop

Through the hooks in `lab/agents.py`, and nowhere else. `lab/bot/agent.py` registers two agents: `pip`, and `pip_alone`, which has no workers and does the work in the chat's own run (lesson 14, router off).

- A chat is a run that parks with `hours: None`: no clock wakes it, only its mailbox does.
- `compacted` may return notes. They are told before the call that follows the compaction, or that one answer would go out without them.
- An agent without tools (`tidy`, the nightly tidy-up) is done when it has answered.
- `lab.bot.triggers.next_moments` tells the scheduler when an FYI has waited long enough or a wait ends. Repeating timers are left out.
- A fork of a chat gets the home, the receipts, the memory and the mail as they were before that step (`lab/bot/fork.py`). Items, tasks and wake-ups are not copied.
- `permissions.doubts` holds functions that the payment gate asks: who gave this order? `lab/bot/orders.py` adds one. A reason that comes back turns the payment into a question for the owner.
- Lessons 17 to 19 are more agents of the same kind, each with its own tools and rules: `clerk` (`lab/skills`), `lead` and `reader` (`lab/hands`), `planner`, `worker` and `checker` (`lab/shift`). `lab.bot.triggers.tick` also calls `lab.hands.team.tick` and `lab.shift.foreman.tick`: they look at the rows of runs that ended, and start the next ones.
- `tests/make_fixtures.py` writes the examples in `ui-fixtures/` from real runs.

## Layout

```
lab/clock.py db.py events.py blobs.py journal.py leases.py runs.py loop.py worker.py server.py
lab/agents.py paths.py guards.py web.py state.py scheduler.py supervisor.py volume.py closer.py
lab/calls.py (one model call) ops.py (one tool call) matters.py (which blocks matter) detail.py replay.py faults.py concepts.py
lab/config.py settings.py orphan.py turns.py programs.py undo.py shelf.py alarm.py
lab/context/ (assemble, tokens, cache, compact, evidence, pins); spill is in lab/ops.py
lab/tools/ lab/policy/ lab/heal/ (approvals, budget, permissions, evaluator, stuck, breaker)
lab/model/ (sim, openai_compatible)
lab/services/
lab/traces/ (titles, spans, trace, table, explore, blocks, sql)
lab/bot/ (home, receipts, mailbox, items, workers, triggers, chat)
lab/memory/ (store, recall, provenance, consolidate)
lab/improve/ (cluster, cases, candidate, gate, rollout)
lab/skills/ (shelf, trial)  lab/hands/ (team, check)  lab/shift/ (foreman)
lab/monitor/ (numbers, alerts, fleet)
lab/lessons/*.py   one file per lesson
ui/ (React)
website/ (the docs site, made from docs/)
docs/lessons/NN-*.md (one per lesson; tests/test_docs.py checks what they quote)
```

### Where the parts meet

- An agent is an `Agent` in `lab/agents.py`: its tools, its rules, and hooks the loop calls (`home`, `deliver`, `recall`, `compacted`, `step_ended`). The bot registers its own in `lab/bot/agent.py`. A tool is a `Tool` in `lab/tools/base.py`.
- Routes: the server includes `router` (from `lab/web.py`) out of `lab/bot/api.py` and `lab/improve/api.py` if they exist.
- Scheduler: on each tick the server calls `tick(conn)` out of `lab/bot/triggers.py` if it exists. A repeating trigger never makes the clock jump, or time would run away.
- Sim rules of the bot live in `lab/bot/sim_rules.py`, and of lessons 17 to 19 in `sim_rules.py` of their folder, under the same import rule as `lab/model/sim.py`.
- Lessons: `lab/lessons/lesson_NN.py` with `LESSON = Lesson(...)`.

## Lessons

1 First run · 2 Killed halfway · 3 Did the payment go through? · 4 Two workers, one job · 5 Forgetting safely · 6 The price of a changed byte · 7 Asleep for two days · 8 Yes to what, exactly? · 9 The invoice that gives orders · 10 It said OK · 11 Going in circles · 12 Money for one · 13 A bot with a home · 14 Busy, but it answers · 15 Memory that lies · 16 Getting better, and proving it · 17 Know-how on demand · 18 Many hands · 19 Hand over the shift · 20 New code, old run · 21 Undo half a job · 22 The job that kills every worker · 23 The alarm that rings twice

The shared world: a small shop, Harbour Street Books, whose agent closes the month. It pays supplier invoices, chases a late delivery, answers the owner, and reports on Monday.

## Checks

`./check.sh`: format, lint, types, unit tests, the crash matrix (every fault point x every service, asserting on the world's own database), UI build and types. The workflows in `.github/workflows/` run the same checks side by side. `./check.sh --fast` leaves out every test that starts a process. A test never asserts on the trace alone when the world can be asked.

The right ending of each cell, where every crash is a real SIGKILL (`after_claim_pause` and the rows that say "freezes": SIGSTOP) followed by a new worker:

| Dies at | Bank | Mail | Texts | Orders |
|---|---|---|---|---|
| `after_claim_pause`, `before_intent`, `after_result`, `mid_compaction`, `before_checkpoint` | once | once | once | once |
| `after_intent`, `after_last_look` (nothing was sent) | once: same key | once: not in the outbox, so sent | **unknown**: a person is asked | once: version unchanged, so set |
| `after_intent`, freezes, and thaws after another worker is done | once: the last look stops it | once: the last look | a person was asked, and the last look stops it | once |
| `after_last_look`, freezes, the same | once: the bank knows the key | **twice**: no check of ours closes this gap | **twice** if the person said "it did not land" | once: version moved |
| `service_committed_no_reply`, `reply_not_saved` | once: the bank knows the key | once: found in the outbox | **unknown**: a person is asked | once: version moved, so read |
