# 2. Killed halfway

**The process dies in the middle of a step. What does the next one know, and what does it do again?**

`uv run python -m lab.lessons run 2`

The job: pay one invoice, then mail the supplier. We kill the worker twice with a real SIGKILL: once after the payment was saved, once after the mail server did its work but before we heard back.

## What goes wrong

With the journal off, nothing is written before a call:

<!-- run 2 1 -->
```text
r1 step 3  Fri 27 Mar 08:00:34
    gate               mail_send: allow, because accounts@dockside.example is in our register
  ✗ fault.kill         Worker w-2 at service_committed_no_reply. SIGKILL: gone
    claim              w-3 took over from w-2, whose lease ran out. Lease 3
  ↺ decide             Read back, no tokens spent: I mail accounts@dockside.example.
    perform            mail_send: 200 OK. SENT mail to accounts@dockside.example: "INV-301 is paid"
WHAT THE WORLD SAYS
  mail     O-1   to accounts@dockside.example: INV-301 is paid  by r1:3:0
  mail     O-2   to accounts@dockside.example: INV-301 is paid  by r1:3:0
```

Worker 3 finds no trace of an attempt. So it thinks it is the first, and the supplier gets two mails.

## How it works

Write twice: what you are about to do (the **intent**), and what came back (the **result**). Each action has a name that never changes: run, step, index. Here `r1:3:0`. A new worker looks that name up first.

<!-- code lab/ops.py Operation.run -->
```python
history = journal.of(self.ctx.conn, self.ctx.run.id, self.ctx.op_id)
if history and history[-1].phase in journal.CLOSED:
    self._say("result", "Already in the journal: read back, not done again", "skipped", {"replayed": True})
    return history[-1]
if history and history[-1].phase != "held":
    return self._out_of_unknown()
```

There are three cases:

- **A result is there.** Use it. Do nothing again.
- **Only an intent.** It may have happened. Find out ([lesson 3](03-did-the-payment-go-through.md)).
- **Nothing**, or an intent that was taken back (*held*) because the run was stopped before sending. Nobody tried. Go.

The model's answer is saved in the same way. That matters more than it seems: asked again, a model may answer differently, and half of the first answer may already be done.

With the journal on, worker 3 sees the intent and searches the outbox:

<!-- run 2 2 -->
```text
    intent             About to call mail_send
  ✗ fault.kill         Worker w-2 at service_committed_no_reply. SIGKILL: gone
    result             Settled (find in outbox). mail_send: 200 OK. SENT mail to accounts@dockside.example: "INV-301 is paid"
```

## Open in the trace

- **Step 1, What happened.** Two workers in one step. After the kill, the lines marked ↺ in the output above are read back, not done.
- **Step 3, Actions.** One operation, ended as `reconciled`, with the way it was found out and the one mail it made.
- **Step 3, Why** (both variants). The model's decision is the same one. Only our notes differ.

## What this does not solve

The journal tells you that you do not know. It cannot tell you what happened. Someone must ask the mail server. Also, our database is set to survive a killed process. If the whole machine loses power, the last few writes can be lost ([how that setting works](https://sqlite.org/wal.html)).

## How real systems do it

- Workflow engines keep a history and [replay it from the beginning](https://docs.temporal.io/workflows), with recorded results in place of real calls. We do the same with our journal. The guide's [Always-on agents](https://garden.hwendev.com/ai-infra/always-on-agents) says a crash resumes "instead of replaying from the start". The code does run from the start; the work is not done again.
- Histories need a limit: one engine stops at [51,200 events](https://docs.temporal.io/workflow-execution/limits).
- Intent and result, with a worked example: [Durable runs](https://garden.hwendev.com/ai-infra/durable-runs).

## Questions

<details><summary>With the journal off, why was the payment in step 1 not made twice?</summary>

That kill came after the result was saved. Only the note before the call was missing, and nobody needed it.
</details>

<details><summary>Why not write the intent and the result in one transaction around the call?</summary>

The mail server is not part of our database. A rollback on our side does not bring the mail back.
</details>

<details><summary>Why must the name of the operation not contain the attempt or the worker?</summary>

Then the second worker would look for another name, find nothing, and do it again.
</details>
