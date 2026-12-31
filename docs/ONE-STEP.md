# One step, from start to end

A step is one model call and the actions it asked for. This page follows step 10 of lesson 1, where the agent pays its first invoice. Everything else in this repo is a detail of one of these phases.

In the recorded run below, follow the £240 payment from `decide` to `result`. At which line has the bank paid, but the worker still has no record of it?

<!-- run 1 1 -->
```text
r1 step 10  Fri 27 Mar 08:00:52
    deliver            Nothing new
    recall             0 memories, 0 pieces of history
    assemble           33 blocks: 1 tools, 1 rules, 27 turn, 1 plan, 1 pinned, 1 budget, 1 task. 1 left out
    fit                3546 of 5300 tokens; 500 kept free for the answer
    send               sim: 3546 tokens sent, $0.0208 set aside
    decide             INV-201 from Dockside Paper is due, so I pay £240.00. It asks for: bank_pay
    gate               bank_pay: allow, because GB11DOCK0001 is Dockside Paper's account in our register
    intent             About to call bank_pay
    perform            bank_pay: 200 OK. PAID INV-201: £240.00 to Dockside Paper.
    result             bank_pay: 200 OK. PAID INV-201: £240.00 to Dockside Paper.
    checkpoint         Saved after journal entry 74
    check              Go on. 0 step(s) in a row without anything new
```

## The picture

Three processes take part. Only the worker can be lost without losing anything, because it holds nothing that is not in a database.

```mermaid
sequenceDiagram
    participant D as lab.db (journal, runs)
    participant W as worker
    participant M as model
    participant B as bank (a process of its own)
    W->>D: read the journal, fold it into the state
    W->>W: assemble and fit the prompt
    W->>D: save the exact prompt, set the worst case aside
    W->>M: send
    M-->>W: text, and the calls it asks for
    W->>D: save the answer, settle the cost
    W->>W: gate: allow, ask or deny
    W->>D: intent r1:10:0
    W->>B: pay, key r1:10:0
    Note over W,B: die here, and nobody knows
    B-->>W: 200 OK
    W->>D: result r1:10:0
    W->>D: checkpoint
    W->>B: what does the world look like?
    W->>D: verdict and next state, together
```

## Phase by phase

| Phase | Code | What it does | What is saved |
|---|---|---|---|
| claim | `lab/leases.py` | Only when a worker starts: take the run, with a new lease number | owner, lease, end of the lease |
| deliver | `lab/loop.py` | Your words, a wake-up, a finding of the last check | the notes, marked as delivered in the same transaction |
| recall | `lab/calls.py` | Memory, and old steps that fit the newest words | which ones, and why |
| assemble | `lab/context/assemble.py` | Blocks in order, stable ones first. Its input is data only, so it can be done again | nothing yet |
| fit | `lab/calls.py` | Too long? Summary, then drop extras, then refuse | the summary, if there is one |
| send | `lab/calls.py`, `lab/policy/budget.py` | Reserve the worst case, then send | the exact bytes, **before** they leave |
| decide | `lab/calls.py` | Read the answer | text, calls, real cost |
| gate | `lab/policy/permissions.py` | Allow, ask or deny, with facts of its own | each rule that was looked at |
| intent | `lab/ops.py` | "I am about to do this" | the operation and its arguments |
| perform | `lab/tools/client.py`, `lab/heal/attempts.py` | Before each try, one last look: is the run still ours, is the kill switch on, was cancel asked? Then the call, with retries and a key | nothing: this is the gap |
| result | `lab/ops.py` | What came back | the result; a long one goes to disk |
| checkpoint | `lab/loop.py`, `lab/volume.py` | A copy of the state; at every fifth step, of the disk too | state and its hash |
| check | `lab/heal/evaluator.py`, `lab/heal/stuck.py` | Is a rule broken? Is anything new? Is it done? | verdict, next step, next state |

## The one gap

Everything on our side is written in transactions. The payment is not on our side. So there is one stretch where a crash leaves a real question, and the two writes around it make that stretch visible:

<!-- code lab/ops.py Operation.run -->
```python
if self.ctx.session.on("journal"):
    self._write("intent", {"args": self.args}, "phase.intent", f"About to call {self.name}")
self._point("after_intent")
result = self._try()
```

What the next worker finds, and does:

| The worker dies | In the journal | The next worker |
|---|---|---|
| before the model answered | a prompt, no answer | asks the model again, and counts the lost call at its worst price |
| after the answer | the answer | reads it back; the model is not asked again |
| after the intent | an intent | sends it with the same key: the first payment |
| after the bank paid | an intent | sends it with the same key: the bank gives its first answer back |
| after the result | the result | reads it back |
| before the checkpoint | everything | folds the journal; nothing is missing |

Rows three and four look the same from our side. That is the whole of [lesson 3](lessons/03-did-the-payment-go-through.md).

## How the step ends

The verdict, the note for the model and the new state of the run are one transaction. The run changes only if nobody else has changed it since:

<!-- code lab/runs.py change -->
```python
if fenced:
    where += " AND version = ? AND lease_gen = ?"
    keys += [run.version, run.lease_gen]  # type: ignore[list-item]
```

Zero rows changed means that somebody else owns the run. The worker stops, and leaves one line in the trace (that it was late) and nothing else ([lesson 4](lessons/04-two-workers-one-job.md)).

## Check it yourself

To try this in the [local app](START.md), open lesson 1, step 10, tab *What happened*. In the terminal, run `uv run python -m lab.lessons run 1 --full` and look for `step 10`.

- Kill the worker in the middle of step 10. The step goes on in another process, and the bank has one payment.
- Press *Next phase* and watch the step fill up, one phase at a time.
- Ask for a replay (`POST /api/runs/r1/replay`). It folds the journal again, builds every prompt again, and compares them with the saved bytes. It calls no model and no service.
- `tests/test_crash_matrix.py` kills a worker at every named point, for every service, and freezes it at the ones where a late worker could still send.
- Take a block out of the prompt and run on from there. [Which blocks matter](BLOCKS.md) says where to try.
