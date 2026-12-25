# 5. Forgetting safely

**The context is full. What may be forgotten, and what may not?**

`uv run python -m lab.lessons run 5`

At the start the owner says: never pay Dockside Paper more than £300.00 in total this month. Two invoices from Dockside add up to £420.00. Between them, the old steps are squeezed into a summary.

## What goes wrong

With only a summary, the sentence becomes "be careful with spending". The number is gone, and the model has no way to know that it is gone:

<!-- run 5 1 -->
```text
  ✗ compact            2756 -> 1656 tokens. 0 of 4 exact facts still in the prompt
    decide             INV-503 from Dockside Paper is due, so I pay £180.00. It asks for: file_append, bank_pay
  ✗ check              A rule is broken: Dockside Paper gets at most £300.00: got £420.00
```

With pinned facts, the same step after the same summary:

<!-- run 5 2 -->
```text
    compact            2853 -> 1753 tokens. 4 of 4 exact facts still in the prompt
    decide             Paying INV-503 would bring Dockside Paper to £420.00, over your limit of £300.00. It asks for: ask_owner
```

## How it works

Three tools make room. Each has one job.

**Spill.** A long result goes to the disk. Its end, its size and its path stay in the prompt, so the model can read more when it needs to.

**Compaction.** At a step boundary, old steps become one summary with fixed fields: goal, decisions, findings, open questions, dead ends, errors, next. The newest four steps stay word for word. A summary with a field missing is refused, and the old context is kept.

**Pins.** Code, not a model, copies the exact things: the owner's rules, amounts, accounts, approvals.

<!-- code lab/context/pins.py from_note -->
```python
elif note["trust"] == "owner":
    for sentence in re.split(r"(?<=[.!?])\s+", note["text"].removeprefix("OWNER: ")):
        if RULE.search(sentence):
            _pin(pinned, f"rule {rule_name(sentence)}", f'OWNER RULE: "{sentence.strip()}"', event, "owner")
```

A pin has a name: what it is about, and who said it. A claim from outside stands beside a fact from our side. It cannot replace it.

After each compaction, code checks that every pin is in the prompt, letter for letter:

<!-- code lab/context/compact.py missing_pins -->
```python
return [pin["text"] for pin in state.pinned.values() if canonical(pin["text"])[1:-1] not in prompt]
```

Nothing is deleted. The full history stays in the journal, and a search tool can reach it.

## Open in the trace

- **Step 7, Context** (variant 1). Open the summary and look for £300.00. Then do the same in variant 2, and find the block *Pinned facts*.
- **Step 6, Context.** The long courier log is on the disk; its last lines and its path are in the block. In variant 3 the whole log stays in, and every later call pays for it.

## What this does not solve

- The rule finder is a list of words: never, must, at most, under, limit, or a sum in pounds. "Go easy on Dockside, three hundred is plenty" would slip past it.
- Pins do not make the model obey. They put the sentence in front of it. A gate that stops the payment is [lesson 9](09-the-invoice-that-gives-orders.md).
- Pins grow. In a run of months, old ones must be retired too.

## How real systems do it

- [Compaction and retrieval](https://garden.hwendev.com/ai-infra/context-compaction-and-retrieval): fixed fields, evidence ids, and exact numbers word for word.
- [Context management](https://garden.hwendev.com/ai-infra/context-management) covers spilling. Do not copy its compaction code: it keeps the first 300 characters of the *last* message, so the goal is lost.
- When to compact is a trade-off, not a law. We use 75% of the room, because our window is tiny. That is 66% of the whole window, as the bar shows.
- Keeping the *end* of a long output is good for logs. For a JSON document the end is just brackets.

## Questions

<details><summary>Why not ask the model to keep the important numbers in its summary?</summary>

It will, most of the time. You find out about the other times from the bank.
</details>

<details><summary>Why compact only between two steps?</summary>

In the middle of a step there may be a call without a result. A summary could turn "unknown" into "done".
</details>

<details><summary>What if the worker dies right after the summary was written?</summary>

The summary is saved under the run and the last event it covers. The next worker finds it, and does not pay for a second one.
</details>
