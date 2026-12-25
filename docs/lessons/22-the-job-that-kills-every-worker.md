# 22. The job that kills every worker

**Three jobs in a row, one worker. The first job crashes whoever touches it. What happens to the others?**

`uv run python -m lab.lessons run 22`

Three invoices wait, and there is one worker for them. The first one is a scan, and the page came without its text. Our own code does not expect that. The process dies.

## What goes wrong

A dead worker is nothing special here. The run is still in the database, so the next worker takes it. That was the good news of lesson 2. Now it is the problem:

<!-- run 22 1 -->
```text
  ✗ fault.empty_page   documents read: The page comes without a text, and our own code does not expect that.
  ✗ worker.crashed     w-1 crashed: TypeError: expected string or bytes-like object, got 'NoneType'
```

The fault is in the **work**, not in the worker. So the second worker dies of it too, and the third. In variant 1 nobody counts. The job is first in the row, so it is handed out first, each time. Twelve workers die, and two good jobs stand behind them for six minutes.

This is a **poison job**. One of them can stop a whole shop.

## How it works

Three things together:

1. **A budget of tries.** Three crashes in a row, and no new worker is started. The count comes from the rows of the workers, so it lives longer than the supervisor.
2. **Waits that grow.** After a crash the job goes to the back and sleeps. The next sleep is twice as long. The others get their turn.
3. **A shelf.** What used up its tries lies there with its last error, until a person looks.

Half of each wait is luck:

<!-- code lab/shelf.py wait_after_crash -->
```python
longest = first * 2 ** (crashes - 1)
# Half of it is sure and half is luck: many runs that fell over the same thing do not come back together.
seconds = longest / 2 + random.Random(f"{run.id}/{run.step}/{crashes}").uniform(0, longest / 2)
```

Without the luck, a hundred jobs that fell together come back together, and fall again.

<!-- run 22 2 -->
```text
    run.set_back       Crash 1. The next try comes in 34 s, and others may work until then
    run.set_back       Crash 2. The next try comes in 62 s, and others may work until then
  ✗ run.shelved        3 workers in a row crashed on this run. It is on the shelf
```

The supplier sends the page again, and you press **Send it again**. The run gets three new tries. It goes on at the step where it stopped, and the choice of the model is read back from the journal:

<!-- run 22 2 -->
```text
    approval.decided   A1: answered (The page has its text now. Send it again.)
  ↺ decide             Read back, no tokens spent: Reading D-2201.
```

## Open in the trace

- **Step 1 of the first run, What happened.** The same error three times, with longer and longer waits.
- **The other two runs** (variant 2). They begin after the first crash.
- **The card in the chat.** It shows the last error. That is what you need to decide.

## What this does not solve

- The shelf mends nothing. If you send the job again and the cause is still there, it comes back after three more tries.
- Somebody must look at the shelf. A shelf that nobody reads is a slow way to lose work.
- A budget can be too small. If the database is down for a minute, good jobs use up their tries too. Longer waits help more than more tries.

## How real systems do it

- [Durable runs](https://garden.hwendev.com/ai-infra/durable-runs): a run that is safe to try again is tried again, also when it should not be.
- Queues call the shelf a **dead letter queue**.

## Questions

<details><summary>Why not mend the code so that it never crashes?</summary>

Do that too. But the next strange page will find another hole. The budget is for the fault that you do not know yet.
</details>

<details><summary>Lesson 11 has retries with waits as well. What is the difference?</summary>

There a call fails, and the worker is alive to count. Here the worker itself dies, so somebody outside must count.
</details>

<details><summary>Why is a worker that was killed from outside not counted?</summary>

A machine that is switched off says nothing about the job. Only a crash on an error of its own counts.
</details>
