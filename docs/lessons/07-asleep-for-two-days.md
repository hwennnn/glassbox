# 7. Asleep for two days

**What is left of an agent while it waits, and who is right when it wakes up?**

`uv run python -m lab.lessons run 7`

The run waits twice: for your yes, and for a supplier who answers in two days. While it waits for you, its disk is lost.

## What goes wrong

No guard is off here. The lost disk is the failure. The newest copy was made after step 5, and since then the agent wrote two lines into its ledger:

<!-- run 7 1 -->
```text
  ✗ volume.lost        The disk is gone
r1 step 9  Fri 27 Mar 08:00:32
    volume.wake        Disk back from v1, which knows the journal up to 38; the journal is at 58. The journal wins: 2 change(s) written again
```

Trust the copy alone, and the ledger says that two payments were never made. The bank says otherwise.

## How it works

**Sleeping is a row in a table.** The worker copies the disk, writes down that it is asleep, and only then puts the disk away. A crash in between loses nothing. Then it saves what it waits for and until when, and exits. No process, no timer in memory, no tokens. The scheduler looks for rows whose moment has come:

<!-- code lab/scheduler.py wake_due -->
```python
if words is None and now >= wait["wake_at"]:
    words = f"WOKE: the time is over. You waited because: {wait['reason']}."
    if wait["kind"] == "event":
        words += f" No mail from {match['sender']} came."
```

A wait for a mail has a latest time too, because the mail may never come. And the run is told *why* it woke. Without that, it would wake into a prompt where nothing seems to have happened.

**The disk is a workspace, not the truth.** Each copy knows how far the journal was when it was made. On waking, everything after that point is done again:

<!-- code lab/volume.py _write_again -->
```python
for entry in journal.read(conn, run_id):
    if entry.seq <= after_seq or entry.kind != "tool" or entry.phase not in journal.CLOSED:
        continue
    if entry.tool == "file_append" and entry.payload["result"]["ok"]:
        append_line(run_id, entry.payload["args"]["path"], entry.payload["args"]["line"], entry.op_id)
```

Each line in a file ends with the name of its operation, so writing it twice leaves one line.

This works because files are ours. A payment is never "done again" here: the journal already has its result.

## Open in the trace

- **Step 9, What happened.** The disk comes back, and both numbers are shown: 38 and 58.
- **Step 14, What happened.** Asleep. Look at the workers: none. Then step 15, two days later: *They agree*, because this copy was made right before the sleep.
- **Files, on the left.** Open `ledger.csv`. Then press *lose it* yourself while the run waits.

## What this does not solve

- Only changes made through our file tools are in the journal. If the agent ran a program that wrote files, the newest copy would be all you have.
- Our copy is a copy of files, and it is simulated in that sense. A real machine snapshot may hold memory and running processes too, and those wake up with old beliefs.
- The world moves while you sleep. An approval may have run out, and a price may have changed. Look again before you act.

## How real systems do it

- [Always-on agents](https://garden.hwendev.com/ai-infra/always-on-agents): machines that sleep, and state that lives outside of them.
- [Agent workflows](https://garden.hwendev.com/ai-infra/temporal-agent-workflows): parking on a signal for days. Its sample waits with no deadline. Give every wait one.
- [Durable runs](https://garden.hwendev.com/ai-infra/durable-runs): waiting as a state of the run, next to running and done.

## Questions

<details><summary>Why not keep the process and call sleep for two days?</summary>

It holds memory for nothing, and the next deploy or crash kills the timer without a trace.
</details>

<details><summary>The disk copy says that a payment is missing, the journal says it was made. Who wins?</summary>

The journal. The copy is older. And if the journal itself is unsure, ask the bank.
</details>

<details><summary>The mail comes while the run is still awake, just before it parks. Is it missed?</summary>

No. The wait is saved, and the scheduler then looks at the inbox, not at a signal that has already passed.
</details>
