# 18. Many hands

**Twenty-four contracts are too many for one head. What do helpers cost, and whom do you believe?**

`uv run python -m lab.lessons run 18`

Which contracts renew by themselves unless we write in April? Six do. One sentence in each contract says it, and a letter changes one of them.

## What goes wrong

**One head.** The context fills up, and is summarised twice. The summary keeps *which* contracts were read, not what stood in them:

<!-- run 18 1 -->
```text
    decide             I write "write in April: D-06, D-22". It asks for: order_set
```

**Helpers, and all is believed.** Six helpers read four each. One could not open D-15, and sent a made-up line for it in the same calm voice. Another ran out of money, and nobody mentions its slice. The list has three contracts, and looks fine:

<!-- run 18 2 -->
```text
  order    ORD-90 is "write in April: D-03, D-09, D-13", version 2
```

**Helpers that all write.** Each writes what it knows over what the others knew. The last one wins.

## How it works

**A clean head.** A helper is a run of its own, and knows only its brief.

**A digest is a claim.** Each line names the contract, the day, the document and the exact words. Code looks whether the helper really read them, in the helper's own journal:

<!-- code lab/hands/check.py digest -->
```python
if pieces is None:
    refused.append(f"{contract}: the helper never read {document}")
elif date not in words or words not in "".join(pieces.values()):
    refused.append(f"{contract}: its words are not in {document}")
```

<!-- run 18 4 -->
```text
  ✗ digest.refused     r5: D-15: the helper never read D-15
    helpers.ended      All 6 slices have ended. The lead wakes with one note
    decide             I write "write in April: D-03, D-06, D-09, D-13, D-15, D-22". It asks for: order_set
```

Good lines carry an evidence id. For a refused line, or two that disagree, the lead opens the source.

**A gap is named.** A slice without a digest is tried once more, with twice the money. After that, the note says `NOT READ`. A killed helper is no gap: the next process reads its journal and goes on.

**One writes.** The tool that changes the list is not in a helper's tool list.

## What it costs

| | New tokens | From the cache | Fullest prompt | Price |
|---|---|---|---|---|
| One small head, wrong | 13,514 | 26,623 | 3,930 | $0.065 |
| Helpers, checked | about 11,000 | about 12,000 | 1,893 | $0.059 |
| One head, big enough | 7,325 | 45,668 | 6,364 | $0.047 |

Prices are made up. In variant 5 the window holds everything, and one head is right and cheapest. Helpers cost more *new* tokens and more money. They cost fewer tokens in all, because one head reads its whole past again at every step.

If it fits in one head, use one head.

## Open in the trace

- **Variant 4, the note that wakes the lead.** The refused line, and the evidence ids.
- **Variant 2, the same note.** Look for D-21 to D-24.

## What this does not solve

- The check finds words, not meaning. A helper can quote the right sentence and draw the wrong conclusion.
- "I found nothing here" has no words to check. Sample some, and read them yourself.

## How real systems do it

- [Parallel agent patterns](https://garden.hwendev.com/ai-infra/parallel-agent-patterns) calls this a swarm: each brief stands alone, a result without evidence is dropped and tried once more, and "a missing slice is a gap, never a pass".
- [Delegating to agents](https://garden.hwendev.com/ai-infra/delegating-to-agents): add agents only as fast as you can check them.

## Questions

<details><summary>Why may two helpers not both write, if each has its own part?</summary>

If the parts are really apart, they may. Here all share one line of text. Give each its own row, or let one put it together.
</details>

<details><summary>Would a second helper on the same slice catch the made-up line?</summary>

Perhaps. But it costs as much again, and looking for the quoted words costs almost nothing.
</details>

<details><summary>Why does the second try get more money?</summary>

The first one ended because the slice is long. The same purse ends at the same place.
</details>
