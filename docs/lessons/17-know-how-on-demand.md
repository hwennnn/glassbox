# 17. Know-how on demand

**The bot knows forty jobs. How does it find the one it needs, and who lets a new one in?**

`uv run python -m lab.lessons run 17`

A desk clerk has forty *skills*: short texts that say how a job is done. A customer sends a signed book back. The right skill is `customer-returns`, and its last line says: signed books get a credit note, not money.

## What goes wrong

**All texts in the prompt.** Each step sends 3,152 tokens or more. The line about signed books is there, in the middle of forty texts, and it is overlooked:

<!-- run 17 1 -->
```text
  order    ORD-41 is "refunded", version 2
```

**One line each, written without care.** Now the prompt is small, and the wrong skill is chosen. One line says "Anything about books, customers or money", the right one says only "Returns.":

<!-- run 17 2 -->
```text
    decide             This looks like book-returns, so I read that skill. It asks for: skill_read
  mail     O-1   to invoices@lanternpress.example: About ORD-41…
  order    ORD-41 is "going back to the supplier", version 2
```

## How it works

**A shelf.** The prompt holds a name and one line per skill. The model asks for the text it wants:

<!-- code lab/skills/agent.py skill_read -->
```python
_at(ctx).emit("skill.read", "clerk", f"{found.name}: {len(found.text)} characters, only for this run")
return Result(found.whole(), trust="system")
```

The text comes back as a result, so it stands at the *end* of the prompt. Everything before it keeps its bytes, and the cache stays good ([lesson 6](06-the-price-of-a-changed-byte.md)). The first request now costs $0.0096 instead of $0.0158 (made-up prices).

**A line is a promise about when.** "Use when a customer sends a book back and wants the money." Say the moment, in the words of the one who asks, and nothing more. Then test it, before a customer does: six requests, and which skill each should find.

<!-- run 17 3 -->
```text
    skill.tested       6 of 6 test requests find the right skill.
```

The careless lines get 1 of 6.

**New skills pass the gate.** After a job without a skill, the bot writes one itself. It may propose it, but not decide that it is good. The gate of [lesson 16](16-getting-better-and-proving-it.md) tries the shelf with and without it on 22 requests of the past year:

<!-- run 17 3 -->
```text
  ✗ skill.judged       lost-parcel: reject. It breaks a case that worked: The customer got a book with torn pages and is not happy.…
    skill.judged       lost-parcel: pass. Better on the held-out cases: 6 fixed, 0 broken, p = 0.0312,…
```

The first draft wanted every request about a parcel, a book or an order. The second says only "lost on its way". After three refusals a run must stop: each try is one more chance for luck. Gate off, the first one ships, and the next day a book that *came back* is sent out again:

<!-- run 17 4 -->
```text
    decide             This looks like lost-parcel, so I read that skill. It asks for: skill_read
  order    ORD-43 is "sent again", version 2
```

## Open in the trace

- **Step 1, Context**, in variants 1 and 3. The block with the skills, and its size.
- **Variant 3, step 2.** The new block is at the end. All above it comes from the cache.
- **Variant 3, second run.** The report of the gate, case by case.

## What this does not solve

- The simulated model counts equal words, and *always* skims the middle of a long block. A real one does better, and fails less predictably.
- Forty lines are paid for in every prompt. With four hundred you need a search in front of the shelf.

## How real systems do it

- [Agent skills](https://garden.hwendev.com/ai-infra/agent-skills) says the same about lines: short, and clear about *when*. It suggests roughly 100 skills at most.

## Questions

<details><summary>Why not put the chosen text at the top, next to the rules?</summary>

Then all bytes after it move, and the whole prompt is paid for again. At the end it costs only itself.
</details>

<details><summary>Two skills are nearly the same. What do you do?</summary>

Make them one, with the difference as a step inside. Or say in each line what the other is for, and add a test request for both.
</details>

<details><summary>Should a rule like "never pay without a yes" be a skill?</summary>

No. A skill may not be read. What must always hold belongs in every prompt, or better, in code.
</details>
