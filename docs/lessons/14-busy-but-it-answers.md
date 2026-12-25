# 14. Busy, but it answers

**The bot is in the middle of long work and you ask something. When do you get an answer?**

`uv run python -m lab.lessons run 14`

You ask Pip to pay eight invoices. After the first payment you ask: "How is it going?"

## What goes wrong

In variant 1 the chat does the work itself:

<!-- run 14 1 -->
```text
    mail.held          A turn is under way, so new mail waits for its end
    message            Done: INV-201, INV-202, INV-203, INV-204, INV-205, INV-206, INV-207, INV-208 are paid.
    message            8 invoices are paid so far.
```

The answer comes when it is of no use.

No guard is off here. This Pip has no workers, and new mail waits until its turn has ended. Orca, too, holds messages while the bot works. Without the wait, the simulated Pip answers after one payment and forgets the other seven.

## How it works

**Split chat and work.** The chat hands long work to a worker, which is a run of its own. The call returns at once:

<!-- code lab/bot/tools.py start_worker -->
```python
item = args["item_id"] or items.create(bot, args["title"], args["goal"], ctx.run.agent)
task = workers.create_task(bot, args["title"], args["goal"], ctx.run.agent, item)
dispatch = workers.launch(bot, task, ctx.run.config_version)
```

<!-- run 14 2 -->
```text
    dispatch.started   disp1: attempt 1 at Pay these invoices by r2
    message            A worker is on it (disp1). Ask me anything meanwhile.
    message            Here is where it stands. disp1 (Pay these invoices) is running at step 2.…
    dispatch.ended     disp1: done: run r2 is done
```

The status is read from the worker's newest event, not from the model's memory.

**The mailbox** holds everything that wants the bot. Mail is saved first and handed over second. A batch is handed again until the bot confirms it, so a crash can repeat mail but not lose it. Small news waits two seconds for company: three notes, one turn.

**A task is the work, a dispatch is one try at it.** A worker seems dead, you start another, and then the first one wakes up and reports. Only the dispatch id tells them apart:

<!-- code lab/bot/workers.py _why_not -->
```python
if dispatch["state"] == "replaced":
    newest = ctx.row("SELECT id FROM dispatch WHERE task_id=? ORDER BY attempt DESC LIMIT 1", task["id"])
    return f"{dispatch_id} was replaced by {newest['id'] if newest else '?'}, so its late report does not count"
```

**Items** are the list of work. "I'm on it" is easy to say, so code checks it against facts:

<!-- code lab/bot/items.py nothing_running -->
```python
alive = live_work(ctx, item["id"])
if item["status"] == "working" and not alive["live_dispatches"] and not alive["live_triggers"]:
    return NOTE
```

A heartbeat looks at this every 30 minutes. It calls the model only when something is wrong:

<!-- run 14 2 -->
```text
  ✗ dispatch.refused   disp2 was replaced by disp3, so its late report does not count
    trigger.quiet      trg1: looked, nothing to do, no model call
    trigger.woke       trg1: item3 (Choose a new courier): nothing is running for it
```

## Open in the trace

- **Step 3, Context.** The WORK note, and the event it was read from.
- **Workers**, in the bot's view. Two dispatches of one task, and the refusal with its reason.
- **Mailbox.** Three shelf notes in one delivery.

## What this does not solve

- The dispatch id refuses a late *report*. It does not undo what the late worker did. For that you need the lease ([lesson 4](04-two-workers-one-job.md)) and the keys ([lesson 3](03-did-the-payment-go-through.md)).
- Pip may still do a short job itself, such as one payment. It is the model that decides what is long, and a real one can decide wrongly.
- A replaced worker hears "stop" at its next step, not at once.
- A worker can be alive and get nowhere. The item sees a worker; [lesson 11](11-going-in-circles.md) sees the circle.

## How real systems do it

- [Router and worker agents](https://garden.hwendev.com/ai-infra/router-worker-agents) makes the same split. In its small test, a single session told to delegate "when appropriate" never did. So give the split to the structure where you can, not to the prompt.
- Orca refuses reports from old attempts too: ["Task id alone cannot authorize completion across racing retries"](https://github.com/stablyai/orca/blob/fe255ac5211564f02045e323c7725012e79752de/src/main/runtime/orchestration/workers/lifecycle/lifecycle-reconciliation.ts#L215-L216).

## Questions

<details><summary>Why is the wake-up a row with a time, and not a timer?</summary>

A timer in memory dies with the process. The row is still there after a crash, and the next look at the clock finds it.
</details>

<details><summary>The bot slept for two days. Does the heartbeat fire ninety-six times?</summary>

No. Missed looks are skipped. One look now says as much as ninety-six would.
</details>

<details><summary>What happens to a message for a worker that has finished?</summary>

Its run is opened again as a new dispatch. It still has its journal, so it knows what it did.
</details>
