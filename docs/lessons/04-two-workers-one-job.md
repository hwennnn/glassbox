# 4. Two workers, one job

**A frozen worker wakes up and still believes the run is its own. What can it break?**

`uv run python -m lab.lessons run 4`

Worker 1 looks one last time: the run is mine. Then a real SIGSTOP stops it, before the request leaves. Its lease runs out. Worker 2 takes over, pays and finishes. Then we thaw worker 1, and it goes on from the very same line.

## What goes wrong

Without keys, our database is safe and the bank is not:

<!-- run 4 1 -->
```text
  ✗ fault.freeze       Worker w-1 at after_last_look. SIGSTOP: frozen
    claim              w-2 took over from w-1, whose lease ran out. Lease 2
    run.done           Done: 4 of 4 checks hold in the world
  ✗ lease.refused      w-1 is late and stops. r1: write refused, lease 1 < 2
WHAT THE WORLD SAYS
  payment  P-1   INV-301 £120.00 to GB11DOCK0001  by r1:1:0
  payment  P-2   INV-301 £120.00 to GB11DOCK0001  by r1:1:0
```

Worker 1 was refused *after* it had paid. Without fencing (variant 2) it is the other way round: one payment, but the finished run is dragged back to step 1 and finishes a second time.

## How it works

A **lease** is ownership with an end: 30 simulated seconds. A thread renews it while the worker lives; that is the heartbeat. A frozen process cannot renew, so the lease runs out and another worker may claim the run.

Every claim adds one to the lease number:

<!-- code lab/leases.py claim -->
```python
taken = runs.change(
    conn,
    run,
    state="running",
    lease_owner=owner,
    lease_gen=run.lease_gen + 1,
    lease_expires_at=now + seconds,
    wake_at=None,
    wait_reason=None,
)
```

Every write carries the number of its writer, and the database compares. This is **fencing**:

<!-- code lab/journal.py check_lease -->
```python
row = conn.execute("SELECT lease_gen FROM run WHERE id = ?", (run.id,)).fetchone()
if row["lease_gen"] != run.lease_gen:
    raise LostRun(f"{run.id}: write refused, lease {run.lease_gen} < {row['lease_gen']}")
```

The check runs inside the transaction of the write. Checked before it, the worker could freeze between the check and the write.

Before each try of an effect the worker looks at its lease again. That stops most late workers before they send:

<!-- code lab/tools/client.py last_look -->
```python
if ctx.session.on("lease_fencing"):
    journal.check_lease(ctx.conn, ctx.run)
```

But a process can freeze after the look and before the bytes leave. This lesson freezes it exactly there. Only the receiver can close that gap, and the bank has never heard of our lease numbers. So two doors need two locks: fencing for our own store, a key for the bank.

## Open in the trace

- **Step 1, What happened.** The freeze, then the claim with lease 2, in one step.
- **Step 1, Actions** (variant 3). The operation of both workers has one name, so the bank gets the same key.
- **Bank, on the left** (variant 1). Two rows made by one operation.

You can do it by hand: *Freeze it*, wait until another worker has the run, then *Thaw it*.

## What this does not solve

- **The gap stays open for mail and texts.** They have no keys. A worker frozen between the last look and the send makes a second mail when it wakes. A test holds this result.
- A heartbeat does not prove that the work moves. See [lesson 11](11-going-in-circles.md).
- We have one clock. On several machines, clocks differ. The lease number does not care.

## How real systems do it

- The classic text on this, with the pause drawn out: [How to do distributed locking](https://martin.kleppmann.com/2016/02/08/how-to-do-distributed-locking.html).
- [Durable runs](https://garden.hwendev.com/ai-infra/durable-runs) says that fencing stops a stale worker. That holds only where the receiver checks the number, and most outside services do not.
- A process [cannot catch or block](https://man7.org/linux/man-pages/man7/signal.7.html) SIGSTOP, so it cannot tidy up before it stops.

## Questions

<details><summary>Could worker 1 check its lease right before it calls the bank?</summary>

It does, before each try. But it can freeze after the check, as here. No check on our side closes that gap.
</details>

<details><summary>Why not make the lease very long, so that nobody takes over by mistake?</summary>

Then a dead worker blocks its run for that long. And a pause can always be longer than your lease.
</details>

<details><summary>Worker 1 was refused. Should it try again?</summary>

No. It has lost the run. It stops. One line in the trace says that it was late.
</details>
