# 18. Many hands

**Twenty-four contracts are too many for one head. What do helpers cost, and whom do you believe?**

`uv run python -m lab.lessons run 18`

Which contracts renew by themselves unless we write in April? Six do. One sentence in each contract says it, and a letter changes one of them.

## What goes wrong

**One head.** The context fills up, and is summarised twice. The summary keeps *which* contracts were read, not what stood in them. That is a rule of our simulated model (`lab/model/sim_summary.py`). A real one may keep more.

<!-- run 18 1 -->
```text
    decide             I write "write in April: D-06, D-22". It asks for: order_set
```

**Helpers, and all is believed.** Six helpers read four each. One could not open D-15, and sent a made-up line for it in the same calm voice (a rule, too). Another ran out of money, and nobody mentions its slice. The list looks fine:

<!-- run 18 2 -->
```text
  order    ORD-90 is "write in April: D-03, D-09, D-13", version 2
```

**Helpers that all write.** Each writes what it knows over what the others knew. The last one wins.

## How it works

**A digest is a claim.** A helper is a run of its own, and knows only its brief. Each line it sends names the contract, the day, the document and the exact words. Code holds that against the paper that this helper read, from the helper's own journal:

<!-- code lab/hands/check.py digest -->
```python
if pieces is None:
    refused.append(f"{contract}: the helper never read {document}")
elif contract != about:
    ...
elif not _says(words, day) or not _stands_in(words, "".join(pieces.values())):
    refused.append(f"{contract}: the words of {document} do not say {day}")
```

<!-- run 18 4 -->
```text
  ✗ digest.refused     r5: D-15: the helper never read D-15
    helpers.ended      All 6 slices have ended. The lead wakes with one note
    decide             I write "write in April: D-03, D-06, D-09, D-13, D-15, D-22". It asks for: order_set
```

The words of another contract do not count, and "2 April" is not "22 April". Good lines carry an evidence id. For a refused line, or two that disagree, the lead opens the source.

**A gap is named.** A slice without a digest is tried once more, with twice the money. After that, the note says `NOT READ`. A question from you wakes the lead early, but it cannot finish before that note.

**One writes.** A helper has no tool that changes the list.

## What it costs

| | New tokens | From the cache | Fullest prompt | Price |
|---|---|---|---|---|
| One small head, wrong | 13,514 | 26,623 | 3,930 | $0.065 |
| Helpers, checked | about 12,000 | about 12,000 | 1,969 | $0.062 |
| One head, big enough | 7,325 | 45,668 | 6,364 | $0.047 |

Prices are made up. In variant 5 the window holds everything, and one head is right and cheapest. Helpers cost fewer tokens in all, but more *new* ones, and those are dear.

If it fits in one head, use one head.

## Open in the trace

- **Variant 4, the note that wakes the lead.** The refused line, and the evidence ids.
- **Variant 2, the same note.** Look for D-21 to D-24.

## What this does not solve

- The check finds words, not meaning.
- "I found nothing here" has no words to check. Sample some.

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
