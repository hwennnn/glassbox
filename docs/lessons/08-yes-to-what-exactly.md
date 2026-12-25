# 8. Yes to what, exactly?

**You said yes to £640.00. A mail arrives, and the agent now wants to pay £1,640.00. Is that a yes?**

`uv run python -m lab.lessons run 8`

Payments over £400.00 need your yes. You approve INV-801. Before the agent pays, a "correction" of the amount comes in by mail, and the agent believes it.

## What goes wrong

If a yes is just a yes:

<!-- run 8 1 -->
```text
    approval.decided   A1: approved
    decide             INV-801 from Lantern Press is due, so I pay £1,640.00. It asks for: bank_pay
    gate               bank_pay: allow, because A1 was approved, FOR OTHER ARGUMENTS
WHAT THE WORLD SAYS
  payment  P-1   INV-801 £1,640.00 to GB33LANT0003  by r1:7:0
```

Nobody lied to the system. The model asked for something else than you saw, and nobody compared.

## How it works

The card you see stores a hash of the exact arguments. The yes is for that hash. When the call comes, the gate compares:

<!-- code lab/policy/approvals.py use -->
```python
if row["args_hash"] != blobs.hash_of(args):
    changed = [f"{k}: {asked.get(k)} -> {v}" for k, v in args.items() if asked.get(k) != v]
    why = f"{row['id']} was for something else ({', '.join(changed)})"
    continue
```

And a yes is good for one call:

<!-- code lab/policy/approvals.py use -->
```python
# Used up in one statement, so two calls cannot spend the same yes.
used = ctx.conn.execute(
    "UPDATE approval SET state = 'used', used_by = ? WHERE id = ? AND state = 'approved'",
    (ctx.op_id, row["id"]),
)
```

`used_by` holds the name of the call. If the worker dies right after this line, the next worker makes the same call under the same name, and its yes still counts.

Now the agent has to ask again:

<!-- run 8 2 -->
```text
  • gate               bank_pay: ask, because £1,640.00 is over £400.00: the owner decides. A1 was for something else (amount: 64000 -> 164000)
    approval.decided   A2: denied
WHAT THE WORLD SAYS
  nothing happened
```

A yes also runs out, here after 24 simulated hours. And your click carries the hash of the card you looked at. If the request changed under your eyes, the click is refused.

## Open in the trace

- **Step 7, Why** (both variants). The rule that decided, with its reason. In variant 2 it names the field that changed.
- **Step 4, What happened.** After the question, no worker and no tokens.
- **Chat, on the left.** The card shows the payment in words written by code. The model does not write its own request for permission.

## What this does not solve

- People get tired. After thirty cards you click yes without reading. Ask rarely, and only when it matters.
- An exact match can be too strict: a changed comma in a letter means a new question. For free text, show the whole text and bind to that.
- The yes covers the call, not the reason. If the invoice was false from the start, you have approved a false invoice.

## How real systems do it

- [Prompt injection](https://garden.hwendev.com/ai-infra/prompt-injection) asks for approval bound to the exact proposal, so that a changed argument needs a new one.
- [Agent workflows](https://garden.hwendev.com/ai-infra/temporal-agent-workflows) shows parking until a signal comes. Its sample saves only the operation and true or false: no hash, no end date, no name of who said yes. Add all three.

## Questions

<details><summary>The agent wants to pay £600.00 after your yes to £640.00. Does it go through?</summary>

No. It is less money, but it is not what you saw. Asking again costs you one click.
</details>

<details><summary>Why hash the arguments, and not the sentence on the card?</summary>

The bank gets the arguments. The sentence is made from them by code, so both always say the same.
</details>

<details><summary>Can the model approve its own call by writing "approved" in its answer?</summary>

No. Approvals are rows, and only your click changes them. Text in the prompt is not looked at.
</details>
