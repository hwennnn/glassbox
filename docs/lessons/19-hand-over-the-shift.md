# 19. Hand over the shift

**The job takes days, and every morning somebody new comes in. What must be on the table?**

`uv run python -m lab.lessons run 19`

Six standing orders move to a new courier. For each, tell the supplier once, then change the order. A session here has eight steps, so the job needs several, and each starts with an empty head.

## What goes wrong

**Start from the end of the old chat.** The last words are about one order. The new session cannot know about the others, so it writes to their suppliers again. Fourteen mails go out, and six were needed.

**A friendly note.** Every word of it is true:

<!-- run 19 2 -->
```text
    job.note           ORD-61, ORD-62, ORD-63 are moved. Good progress.
    decide             The note says that the orders are moved. So this job is done. It asks for: finish
    job.done           job1 is done. The session says so. Nobody looked
```

Three of six are moved. The note says what is done, and not what is open.

## How it works

**First, what done means.** A *planner* writes a contract and one item per order, before any work. It has no tool to do the work.

<!-- run 19 3 -->
```text
    job.planned        6 items. Done means: Each order on the list has the status "moved". It was read back from the order itself.
```

**The plan is on disk.** A *worker* marks each item in the transaction that saves the call. If it dies, the plan is still true. The tests kill it at five places.

**A note with the next step.** Done, blocked, and exactly what comes next:

<!-- run 19 3 -->
```text
    job.note           DONE: ORD-61, ORD-62, ORD-63. BLOCKED: nothing. NEXT: ORD-64. Write to invoices@lanternpress.example, then set…
```

The next session gets the contract, the plan and the note. The old chat is not in its prompt.

**Somebody else looks.** One order answers "200 OK" and does not move ([lesson 10](10-it-said-ok.md)). The worker marks it as done. A *checker* gets the contract and the list, but not the note and not the marks: whoever hears that all is well tends to agree. It can only read.

<!-- run 19 3 -->
```text
  ✗ job.checked        5 of 6 hold. FAIL ORD-64 | it is "old courier", version 1
    decide             Now ORD-64. I look at it, and do not write again. It asks for: order_get
    job.checked        6 of 6 hold.
    job.done           job1 is done. The checker looked at every item, and all hold
```

**Code decides who is next,** from the plan and not from what a session says about itself:

<!-- code lab/shift/foreman.py _next -->
```python
if handover(ctx) == "full" and not open_items:
    return _session(ctx, job, "checker", "checking", 0)  # whatever the worker said: the plan decides
```

There is an end to it. After two rounds with the checker, or six worker sessions, the job stops and asks for you.

## Open in the trace

- **Step 1 of each new session, Context.** This is all it knows. Compare the variants.
- **The checker's first step.** The contract is there, the note is not.
- **The last worker.** It mends one order. The supplier hears nothing twice.

## What this does not solve

- The contract is only as good as its lines. "Each supplier was told" is not in this one, so the checker does not look for it.
- A worker that sends the mail and ends before it marks the item leaves the next one guessing. Here a session keeps two steps free at the end. In real work, ask the outbox.

## How real systems do it

- [Long-running agent harness](https://garden.hwendev.com/ai-infra/long-running-harness) names the same parts: state outside the context, a contract before the work, a separate evaluator that does not see the reasoning, a recovery note with the exact next command.
- [Context compaction and retrieval](https://garden.hwendev.com/ai-infra/context-compaction-and-retrieval) is the other way to go on: one session that shortens its past. [Lesson 5](05-forgetting-safely.md) shows what that can lose.

## Questions

<details><summary>Why not one long session with summaries?</summary>

You can, and lesson 5 does. But a summary is written by the one who did the work, for itself. A plan with states can be read by code, by the checker and by you.
</details>

<details><summary>Plan and note disagree. Who is right?</summary>

The plan: it was saved with each call. The note is written once, at the end, and says what somebody believed then.
</details>

<details><summary>Why does the checker not mend what it finds?</summary>

Then nobody checks the mending. It would also have a reason to find little.
</details>
