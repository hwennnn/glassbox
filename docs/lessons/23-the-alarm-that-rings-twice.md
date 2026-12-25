# 23. The alarm that rings twice

**Pay the courier each morning at 8. Two schedulers run, and the machine is off all weekend. What is paid?**

`uv run python -m lab.lessons run 23`

An alarm starts a run at each planned time. Each morning has an invoice of its own: INV-2327 is for Friday the 27th. It looks like the simplest part of the system.

## What goes wrong

Last week somebody deployed a new scheduler and forgot to stop the old one. Both look at the clock, and both ring. In variant 1 each ring starts a run:

<!-- run 23 1 -->
```text
  • alarm.rang         Scheduler A rang for Fri 27 Mar 08:00:00
  • alarm.rang         Scheduler B rang for Fri 27 Mar 08:00:00
    run.done           Done: 2 of 2 checks hold in the world
  payment  P-1   INV-2327 £15.00 to GB44QUAY0004  by r1:1:0
  payment  P-2   INV-2327 £15.00 to GB44QUAY0004  by r2:1:0
```

The keys of lesson 3 do not help. They protect one payment of one run, and these are **two runs**. Each one did its job well, and each one says that it is done.

Then the machine is off from Friday evening to Monday morning. Nobody rings on Saturday and Sunday. An alarm that did not ring leaves no error behind.

## How it works

**The planned time is the key.** Not the time on the clock: a ring that comes late still means the same morning. One planned time can have one run:

<!-- code lab/alarm.py _ring -->
```python
key = (session.id, due)
has = conn.execute("SELECT run_id FROM alarm_run WHERE session_id = ? AND due = ?", key).fetchone()
if has and session.on("due_key"):
```

The run, its key and the next time are saved in one transaction. So a crash cannot come between them.

<!-- run 23 2 -->
```text
  • alarm.rang         Scheduler A rang for Fri 27 Mar 08:00:00
  • alarm.kept         Scheduler B rang for Fri 27 Mar 08:00:00 too. That time has its run already, so nothing was started
```

**For missed times there is a rule, and you choose it before.** Variant 2 skips them, and Monday's run says so:

<!-- run 23 2 -->
```text
  • alarm.rang         Scheduler A rang for Mon 30 Mar 08:00:00. 2 time(s) before it were missed, and the rule is: skip them
```

Variant 3 makes up for them. Each late run is told which morning it is for:

<!-- run 23 3 -->
```text
  • alarm.rang         Scheduler A rang for Sat 28 Mar 08:00:00, 48 hours late
  • alarm.rang         Scheduler A rang for Sun 29 Mar 08:00:00, 24 hours late
```

Which rule is right? Ask what a missed time costs. A payment for each day must be made up for. "Look at the inbox" must not: one look on Monday sees it all.

## Open in the trace

- **The runs, side by side.** Variant 1 has two for the same morning. Variant 3 has one for each.
- **Shop, Payments.** Count the invoices, not the runs.
- **The first lines of Monday's run** (variant 2). They say what was skipped.

## What this does not solve

- If the machine never comes back, nobody rings and nobody tells you. Something outside must notice the silence.
- A long time off and the rule "make up for it" start many runs at once. Set a limit.
- A person can still start the same job by hand. That run has no planned time, so the key does not know it.
- Clocks move for summer time. An alarm at 02:30 can come twice in one night, or not at all.

## How real systems do it

- [Durable runs](https://garden.hwendev.com/ai-infra/durable-runs): the schedule is a row, and not a timer in the memory of a process.
- Most schedulers have a setting for missed times. Look up what yours does when nobody has set it.

## Questions

<details><summary>Why not simply make sure that only one scheduler runs?</summary>

Try to. But at a deploy or a takeover there are two for a moment. The key is right in that moment too.
</details>

<details><summary>Would the check of the bank find the double payment?</summary>

"Nothing is paid twice" would find it, after the money is gone. The key stops the second run before it starts.
</details>

<details><summary>Why is the key the planned time, and not the day?</summary>

An alarm may ring each hour. The planned time is right for every alarm, and it never depends on when somebody looked.
</details>
