# 21. Undo half a job

**Order, pay, book. The order is in, the money is gone, and there is no van. What now?**

`uv run python -m lab.lessons run 21`

The owner wants shelves on 2 April. That takes three things: order them, pay for them, book the van. The van is full, and the courier says so clearly. Trying again will not help.

## What goes wrong

In variant 1 nobody has a plan for this. The agent did all it could, so it says that it is done:

<!-- run 21 1 -->
```text
  ✗ result             van_book: ERROR 422: Van on 2 April is full
    result             finish: CLAIMED to be finished.
  payment  P-1   INV-2101 £180.00 to GB22TIDE0002  by r1:3:0
  order    ORD-21 is "ordered", version 2
  order    VAN-9 is "full", version 1
```

Paid shelves, and nobody who brings them. Each step was right. Only the whole is worth nothing.

A database would roll back. The bank and the supplier do not share a transaction with you, so you need another way.

## How it works

Each thing has an **opposite**: a refund for the payment, a cancellation for the order. The engine reads the journal from the end, and runs the opposite of each thing that was done. Newest first, because a later thing may lean on an earlier one.

<!-- code lab/undo.py plan -->
```python
case "bank_pay":
    back.append(Opposite(entry, TOOLS["bank_refund"], args))
case "order_set":
    now = {**args, "status": "cancelled", "expect_version": args["expect_version"] + 1}
    back.append(Opposite(entry, TOOLS["order_set"], now))
```

**Undoing can fail halfway too.** In variants 2 and 3 the worker is killed right after the bank gave the money back. So an opposite is an operation like any other. It has a line in the journal, and a name made from the thing that it takes back:

<!-- code lab/undo.py op_id -->
```python
return f"{run.id}:{step}:undo-{opposite.of.op_id.split(':', 1)[1].replace(':', '-')}"
```

That name is also the key for the bank. The next worker makes the same list again. What is in the journal is read back, and what is unknown is asked with the same key:

<!-- run 21 3 -->
```text
  • undo.started       van_book was refused: ERROR 422: Van on 2 April is full. 3 thing(s) to take back, newest first
  ✗ fault.kill         Worker w-1 at service_committed_no_reply. SIGKILL: gone
  ↺ result             Already in the journal: read back, not done again
    result             Settled (settle refund). bank_refund: 200 OK. INV-2101 was paid back: £180.00 from Tidewater Boxes.
    undo.done          3 of 3 things were taken back
```

Variant 2 has the same kill and a new key for each try. The money comes back twice, and the supplier will notice:

<!-- run 21 2 -->
```text
  payment  P-2   refund of INV-2101 £-180.00 to GB22TIDE0002  by r1:5:undo-3-0
  payment  P-3   refund of INV-2101 £-180.00 to GB22TIDE0002  by r1:5:undo-3-0
```

At the end the same judge looks at the world: the job is done as a whole, or not at all.

## Open in the trace

- **Step 5, What happened** (variant 3). One refusal, three opposites, two workers.
- **Shop, Payments.** The payment is still there, with a refund below it.
- **Files, `ledger.csv`.** The first line stays, and a second one takes it back.

## What this does not solve

- An opposite is not a rollback. For some minutes the order was real, and the supplier may have begun to pack.
- Some things have no opposite. A mail or a text stays out. The run counts them and says so.
- An opposite can be refused too: no refund after 14 days. Then the run says what is left, and a person must act.
- Ask first what can fail. Here, booking the van before paying would have cost nothing. Put the step that is hard to undo last.

## How real systems do it

- [Agent workflows](https://garden.hwendev.com/ai-infra/temporal-agent-workflows): this pattern is called a saga, and its opposites are called compensations.
- [Durable runs](https://garden.hwendev.com/ai-infra/durable-runs): an undo is work, so it needs a journal like all work.

## Questions

<details><summary>Why does code do this, and not the model?</summary>

The list is in the journal, and the order is fixed. A model could forget one, and it would cost a call for each.
</details>

<details><summary>What if you press Cancel in the middle of the job?</summary>

It is the same case: the job will not be finished. What was done is taken back, and then the run ends as cancelled.
</details>

<details><summary>Should every failed run undo what it did?</summary>

No. Five paid invoices are worth something without the sixth. Only a job that counts as a whole says `all_or_nothing`.
</details>
