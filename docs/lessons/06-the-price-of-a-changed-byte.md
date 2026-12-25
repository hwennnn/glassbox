# 6. The price of a changed byte

**Why does the same work cost twice as much when the clock stands at the top?**

`uv run python -m lab.lessons run 6`

Four invoices, eleven steps, three times. Only the prompt is laid out differently.

## What goes wrong

Variant 1 has the current time in the first lines, where many people put it:

<!-- run 6 1 -->
```text
RUN r1 is done after 11 steps, $0.0651 (made-up prices)
```

Variant 2 has the same line at the end:

<!-- run 6 2 -->
```text
RUN r1 is done after 11 steps, $0.0298 (made-up prices)
```

Same steps, same payments, less than half the price.

## How it works

An agent sends its whole history at every step. Most of that text was sent before. A provider can reuse its work on it, under one hard rule: the bytes must be equal **from the very start**. It stops at the first difference, and everything after that is paid for again.

So where a block stands matters as much as what it says. Our order: tools, rules, home notes, summaries, turns (only ever added to), and then the tail. The tail holds what changes at each call: plan, pinned facts, time, money left, task.

Our model of the cache hashes the prompt block by block, and finds the longest start that is still held:

<!-- code lab/context/cache.py plan -->
```python
prefixes, running = [], hashlib.sha256(space.encode())
for block in blocks:
    running.update(block.bytes.encode())
    prefixes.append(running.hexdigest())
...
# The longest held prefix counts, and everything in front of it is part of it.
reach = max((i for i, prefix in enumerate(prefixes) if prefix in held), default=-1)
```

Then it counts the money:

<!-- code lab/context/cache.py price -->
```python
units = plain + written * cfg["price_cache_write"] + cached * cfg["price_cache_read"] + output * cfg["price_output"]
```

Writing costs 1.25 times the normal price, reading 0.1. Variant 1 reads back only the tools, and writes all the rest again at every step. For that part it is *worse* than having no cache.

## Open in the trace

- **Any step from 2 on, Context** (variant 1). The mark *broke here* stands at block 2, the rules, every time.
- **The same step** (variant 2). Everything but the newest turns and the tail is read from the cache.
- **Step 5, Context** (variant 3). The bytes are equal, and still nothing is read. A slow document at step 4 took six minutes, and an entry lives for five:

<!-- run 6 3 -->
```text
  ✗ fault.slow         documents read: It works, but takes six simulated minutes.
RUN r1 is done after 11 steps, $0.0370 (made-up prices)
```

## What this does not solve

- The cache is simulated, and the prices are made up. The ratios are usual ones.
- Compaction breaks the prefix, once each time. That is a price worth paying, but compacting at every step would cost more than it saves.
- A cheap prompt is not a good prompt. The cache says nothing about what belongs in it.

## How real systems do it

- [One provider's rules](https://platform.claude.com/docs/en/build-with-claude/prompt-caching): tools, then system, then messages. Entries live five minutes, or an hour at twice the input price. Each use renews them for free. Prompts below a minimum size are not cached at all.
- [Context management](https://garden.hwendev.com/ai-infra/context-management) says it well: never a timestamp at the start, and history is only added to. But its picture has git status and memory in a changing *system* block. That block stands in front of the messages, so each change pays for the whole history again. Put it in the tail.

## Questions

<details><summary>You sort the tools by how often they were used. What happens?</summary>

The order changes, so the very first block changes, and nothing after it can be read.
</details>

<details><summary>Why is the tail not written to the cache?</summary>

It will be different next time. You would pay 1.25 to write it, and never read it.
</details>

<details><summary>The agent sleeps for two days. What does its first call cost?</summary>

A full write. No entry lives that long. If you must compact anyway, do it before the sleep, while the cache is warm.
</details>
