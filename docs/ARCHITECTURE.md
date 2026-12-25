# Architecture and contract

This file is the contract between the parts. Change it in the same commit as the code that needs the change.

## What it must teach

How an agent keeps working for days: it survives crashes, forgets safely, sleeps, wakes, remembers, notices it is wrong, and gets better without cheating. Second: how a chat bot that lives for months is built around a model whose context nobody controls.

The reader is an engineer who wants the real mechanics. So:

1. **Nothing is faked for show.** The trace is the event log the agent runs on. A crash is SIGKILL on a real process. A lost reply is a service that committed and did not answer. The context on screen is the bytes that were sent, saved before sending.
2. **The simulated model only sees its prompt.** It gets the rendered request and nothing else. Take a block out and it does the wrong thing, fluently, because the fact is not there.
3. **Honest words.** Never "exactly once": say effectively once, with a named unknown state. A simulated reply is labelled as simulated. "Why" shows inputs, rules and evidence, never a story the model tells about itself.
4. **Every guard can be switched off** in a lesson, so the failure is seen first and the guard second.

## Where truth lives

The database is the truth. The model's context is a cache of it. The agent's disk (the volume) is a workspace that can sleep, be checkpointed and be cloned. A snapshot of a machine cannot say whether a payment landed; the journal, with a question to the bank, can.

## Processes

| Process | Owns | Why separate |
|---|---|---|
| `server` | HTTP API, event stream, scheduler, supervisor of workers, the UI files | Closing the browser changes nothing; it only reads |
| `worker` (one or more) | Claims a run, drives the loop | Must be killable with SIGKILL at any line |
| `services` | The mock world, in a database of its own | What the world committed must survive the worker's death |

All on localhost. State in `data/`: `lab.db`, `world.db`, `volumes/<run>/`. SQLite in WAL mode. Python 3.12+, few dependencies. UI in TypeScript and React.

## Clock

One simulated clock, stored in `lab.db`, used for leases, cache lifetimes, key expiry, wake-ups and approvals. It moves in three ways: a small fixed cost per action, "advance" from the UI, and the scheduler jumping to the next wake-up when nothing can run. Every event has simulated and real time. No code outside `lab/clock.py` reads the wall clock for a decision.

## Tables in `lab.db`

```
session(id, lesson, guards_json, created_at)
run(id, session_id, agent, goal, acceptance_json, state, step, version,
    lease_owner, lease_gen, lease_expires_at, pause_mode, cancel_requested,
    budget_limit, budget_reserved, budget_used, wake_at, wait_reason, config_version, parent_run_id, forked_at_step)
    state: ready | running | parked | needs_you | done | failed | cancelled
journal(run_id, seq, op_id, step, kind, tool, phase, lease_gen, args_hash, payload_ref, at)
    phase: intent | result | failed | unknown | reconciled
event(seq INTEGER PRIMARY KEY AUTOINCREMENT, session_id, run_id, step, type, actor, summary, payload_ref, at_sim, at_real)
manifest(call_id, run_id, step, block_no, layer, title, origin_event, reason, tokens, sha, cache)   -- cache: read | write | none
dropped(call_id, layer, title, origin_event, reason, tokens)
model_call(call_id, run_id, step, model, mode, request_ref, reply_ref, prefix_hash, broke_at_block,
           tok_input, tok_cached, tok_written, tok_output, cost, at)
blob(sha, media, bytes)
approval(id, run_id, op_id, args_hash, args_ref, state, decided_by, policy_version, expires_at)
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

A run's state changes only by `UPDATE ... WHERE id=? AND version=? AND lease_gen=?`. Zero rows changed means someone else owns it: stop.

## One step

A step is one model call and the operations it asked for. Every phase writes an event, and the UI can pause between phases.

`claim → deliver (mail, wake reason, receipts) → recall → assemble → fit (budget, spill, compact) → send → decide → gate (policy, approval, spend) → intent → perform → result → checkpoint → check (evaluator, stuck, stop rules) → continue | park | finish`

Named fault points: `before_intent`, `after_intent`, `service_committed_no_reply`, `reply_not_saved`, `after_result`, `mid_compaction`, `before_checkpoint`, `after_claim_pause` (the worker freezes; another takes over). Service faults: `slow`, `error_500`, `rate_limited`, `says_ok_does_nothing`, `lost_reply`.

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
- **Compaction**: at a step boundary only, into fixed fields (goal, decisions, findings with evidence ids, open questions, dead ends, unresolved errors, next). Exact amounts, ids, approvals and limits are pinned and copied by code, never summarised. Idempotent by (run, up to event). The full history stays readable through a search tool.

## Guards (each can be off in a lesson)

`journal, idempotency_keys, reconcile, lease_fencing, pinned_facts, stable_prefix, spill, approval_binding, permission_gate, provenance, evaluator, stuck_detection, circuit_breaker, budget_reserve, receipts, memory_putback, release_gate`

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

`openai_compatible`: any endpoint with that API, from `GLASSBOX_BASE_URL`, `GLASSBOX_API_KEY`, `GLASSBOX_MODEL`. Off unless set, with a hard spend cap per session. The UI always says which one answered.

## HTTP API (JSON, localhost only)

```
GET  /api/lessons                        list with guards, faults and what to look at
POST /api/sessions                       {lesson, guards?, model?} -> {session_id, run_ids}
GET  /api/sessions/:id                   runs, guards, clock, faults
GET  /api/events?session=&after=         page of events
GET  /api/stream?session=&after=         the same as server-sent events; resumes by seq
GET  /api/runs/:id                       run row, steps[] (step, title, phases, badges, cost)
GET  /api/runs/:id/steps/:n              StepDetail (below)
GET  /api/runs/:id/state?at=seq          journal, plan, pinned facts, budget as they were at that event
GET  /api/blobs/:sha
POST /api/runs/:id/control               {action: play|pause|step|phase|cancel|kill_worker|freeze_worker|stop_all}
POST /api/runs/:id/fork                  {step, guards?, drop_block?, edit?} -> new run (a fork calls the model again)
POST /api/runs/:id/replay                verifies the journal reproduces the state; calls no model and no service
POST /api/messages                       {session, to, text}
POST /api/clock/advance                  {seconds} or {to: "next_wake"}
POST /api/faults                         {session, point, match, times}
POST /api/approvals/:id                  {decision, args_hash}
GET  /api/world?session=                 bank, mail, texts, orders, inbox, documents, each row with the op that made it
GET  /api/volume/:run?path=              files, checkpoints; POST .../checkpoint, .../clone, .../sleep
GET  /api/bot/:agent                     home on disk, what the model holds (receipts), items, mailbox, tasks, triggers
PUT  /api/bot/:agent/files               {path, text}   edit SOUL.md or MEMORY.md as the owner
GET  /api/approvals?session=             approvals with the exact arguments and the text shown
GET  /api/improve  POST /api/improve/... cases, clusters, candidates, gate reports, versions
```

Answers not spelled out here have their exact shape in `ui/src/api/types.ts`. Chat is the events of type `message`; the text is in `payload_ref`.

```ts
type StepDetail = {
  run_id: string; step: number; title: string; at_sim: number; config_version: string;
  phases: { name: string; event_seq: number; ms_sim: number; status: "ok"|"fail"|"skipped"|"unknown"; summary: string }[];
  context: { call_id: string; window: number; reserved_output: number; estimate: number;
    blocks: { no: number; layer: string; title: string; reason: string; origin_event: number|null; tokens: number;
              cache: "read"|"write"|"none"; changed: "same"|"new"|"edited"; text_ref: string }[];
    dropped: { layer: string; title: string; reason: string; origin_event: number|null; tokens: number }[];
    broke_at_block: number|null; broke_why: string|null };
  call: { model: string; mode: "sim"|"live"; reply_ref: string; tokens: {input:number;cached:number;written:number;output:number}; cost: number } | null;
  why: { rules_matched: {id:string; text:string; from_block:number}[]; policy: {rule:string; verdict:"allow"|"deny"|"ask"; because:string}[];
         alternatives: {action:string; rejected_because:string}[] };
  ops: { op_id: string; tool: string; args: unknown; phase: string; replayed: boolean; result_ref: string|null; world_rows: string[] }[];
  saved: { table: string; key: string; before: unknown; after: unknown }[];
  concepts: { id: string; title: string; one_line: string; doc: string; code: string }[];
};
```

## Layout and owners

```
lab/clock.py db.py events.py blobs.py journal.py leases.py runs.py loop.py worker.py server.py   engine
lab/context/ (assemble, tokens, cache, spill, compact, evidence)                                  engine
lab/tools/ lab/policy/ lab/heal/ (approvals, budget, permissions, evaluator, stuck, breaker)      engine
lab/model/ (sim, openai_compatible)                                                               engine
lab/services/                                                                                     engine
lab/bot/ (home, receipts, mailbox, items, workers, triggers, chat)                                bot
lab/memory/ (store, recall, provenance, consolidate)                                              bot
lab/improve/ (cluster, cases, candidate, gate, rollout)                                           bot
lab/lessons/*.py                                                                                  the owner of the mechanism
ui/                                                                                               ui
docs/lessons/*.md                                                                                 docs, after the mechanisms work
```

## Lessons

1 First run · 2 Killed halfway · 3 Did the payment go through? · 4 Two workers, one job · 5 Forgetting safely · 6 The price of a changed byte · 7 Asleep for two days · 8 Yes to what, exactly? · 9 The invoice that gives orders · 10 It said OK · 11 Going in circles · 12 Money for one · 13 A bot with a home · 14 Busy, but it answers · 15 Memory that lies · 16 Getting better, and proving it

The shared world: a small shop, Harbour Street Books, whose agent closes the month. It pays supplier invoices, chases a late delivery, answers the owner, and reports on Monday.

## Checks

`./check.sh`: format, lint, types, unit tests, the crash matrix (every fault point x every service, asserting on the world's own database), UI build and types. No hosted CI. A test never asserts on the trace alone when the world can be asked.
