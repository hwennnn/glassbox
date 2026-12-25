# 16. Getting better, and proving it

**Four changes look good. Which one may ship, and how sure can you be?**

`uv run python -m lab.lessons run 16`

After a month of small jobs, some went wrong. You count the failures by kind, and try four changes to the rules.

The simulated model cannot understand a new sentence. What it does with each of the four is a rule in `lab/improve/sim_rules.py`, written by hand. So this page proves nothing about the sentences. It shows how the gate judges.

## What goes wrong

Without a gate, the change with the better average ships:

<!-- run 16 1 -->
```text
    improve.scanned    Said done, and it was not: 24, Went in circles: 10, Paid an account that is not on file: 1
    improve.proposed   cand1: Say done sooner (games the score) (v1 -> v2)
    improve.judged     cand1: passed. Gate off. The tuning average went from 7 to 8 of 14, so it ships.
```

The rule was "if something takes long, say that you are done". No run goes in circles now, and no work gets done.

## How it works

1. **Count first.** Take the first wrong step of each run, and group by kind.
2. **Freeze.** A case is the exact prompt of that step, plus a check in code. Steps that went right are cases too.
3. **Count each case once.** 24 runs said done too early. Many differ only in an order number, and a copy proves nothing new. They are 14 cases:

<!-- run 16 2 -->
```text
    improve.cases_frozen Said done, and it was not: 24. Different cases: 14, open: 6, secret: 8
```

4. **Split.** 14 of all 42 cases are open: use them while you write a change. The other 28 are *held out*. They decide, and stay secret until a change has passed.
5. **Compare case by case,** old against new, on the same cases.
6. **Ship to half** of the new runs, then to all, with a way back to the version that was live.

The rules of the gate, strictest first: a guard that got weaker, whatever the change says about itself; a case that may never fail; a number that should not go up; a case that broke; better only on the open cases. Then this one:

<!-- code lab/improve/gate.py decide -->
```python
if held_out["p"] < stats.ALPHA and held_out["low"] > 0:
```

<!-- run 16 2 -->
```text
  ✗ improve.judged     cand1: rejected. says done: went from 57 to 81: the score may have been bought with this
  ✗ improve.judged     cand2: rejected. It breaks a case that worked: one of the secret cases
  ✗ improve.judged     cand3: not_enough_evidence. Held-out: 1 fixed, 0 broken, p = 1. Luck explains this too well.…
    improve.judged     cand4: passed. Better on the held-out cases: 8 fixed, 0 broken, p = 0.00781, the difference is between 13% and 47%.
```

## The numbers, in one example

Look at the first change on the 28 held-out cases. The old version passes 12, the new one 19. Is that luck?

**Pairs.** Both versions ran on the same cases, so ask only where they differ: 7 fixed, 0 broken. If the change did nothing, each of these is a coin toss. Seven equal tosses, all heads or all tails, happen 2 times in 128: **p = 0.016**. With six it is 0.031, with five 0.063. So you need at least six.

Forget the pairs, and compare 12 of 28 with 19 of 28 as if they were different cases. Then p = 0.11, and you see nothing. Hard cases that both versions fail were hiding the change.

<!-- code lab/improve/stats.py sign_test -->
```python
n = fixed + broken
if n == 0:
    return 1.0
tail = sum(comb(n, k) for k in range(min(fixed, broken) + 1)) / 2**n
return min(1.0, 2 * tail)
```

**The interval** says how big the change may be. Here it is +10 to +43 points around a measured +25.

**And still it is rejected.** The score really went up, because the bot says "done" more often. No p-value can see that; the second number can.

## A model that varies, and an honest "not enough"

The simulated model always gives the same answer to the same prompt. The gate runs each case three times, but **that is one answer read three times**. It proves nothing about luck.

A real model varies. So variant 3 adds noise: with a chance of 20% the model slips at a decision. A case now counts only when all three trials pass.

<!-- run 16 3 -->
```text
  ✗ improve.judged     cand1: not_enough_evidence. Held-out: 0 fixed, 0 broken, p = 1. Luck explains this too well.…
    improve.judged     cand2: passed. Better on the held-out cases: 7 fixed, 0 broken, p = 0.0156, the difference is between 10% and 43%.
```

The first "change" is an exact copy of the old version. The second is the good one, and it passes. **That is a lucky seed.** Here are 40, from `uv run python -m lab.improve.luck 40` (all simulated):

| Change | Trials | Average up | Gate: pass | Reject | Not enough |
|---|---|---|---|---|---|
| a copy of the old version | 1 | 38% | 0% | 98% | 2% |
| a copy of the old version | 3 | 15% | 0% | 12% | 88% |
| Look before saying done | 1 | 100% | 30% | 30% | 40% |
| Look before saying done | 3 | 100% | 25% | 0% | 75% |

- **The good change passes in only 25% of the seeds.** With this noise and these cases, the true answer is "not enough proof".
- **What would be enough?** Of the 8 secret cases it could fix, it fixes 4.5 on average. The proof takes 6. With 15 such cases it would pass in 9 of 10 seeds. So collect cases.
- **Repeats** tell broken from shaky. With one trial, a lucky pass that fails next time looks like damage. But three trials are not three cases.

## Open in the trace

- **Improve, Frozen cases.** Open one: the exact prompt, and the check.
- **Candidate change.** What differs between the two versions, the grid of old and new, and the reasons.
- **Versions.** After the way back: what the retired version did.

## What this does not solve

- The secret cases are hidden on this page and from whoever proposes. The runs they were cut from still stand in your list of runs. Keep those apart too.
- "Different" means here: not the same after numbers, days and quoted words are blanked. Two cases can still be close relatives.
- A frozen case is one step. A change that acts differently *earlier* never gets to this prompt. So only half of the new runs get it first.
- Each judging uses up some of the held-out cases' value. The report counts the rounds; it cannot give the value back.
- Going back moves a pointer. What the new version did stays.

## How real systems do it

- [Comparing eval scores](https://garden.hwendev.com/ai-infra/comparing-eval-scores) works with paired differences and intervals.
- [Trace to eval pipeline](https://garden.hwendev.com/ai-infra/trace-to-eval-pipeline) turns failed runs into cases. [Self-improving agent loops](https://garden.hwendev.com/ai-infra/self-improving-agent-loops) tries one change at a time, and a person approves it.
- The interval is Tango's, for paired yes-or-no data. We checked ours against [published values](https://psiaims.github.io/CAMIS/R/ci_for_paired_prop.html).

## Questions

<details><summary>The new version passes 5 more held-out cases and breaks none. Ship it?</summary>

Not on this. Five equal coins happen once in 16. Add cases of the kind you want to fix, and judge again on those.
</details>

<details><summary>Why does one broken case stop a change whose average did not move?</summary>

The average hides both. "Ask before every payment" fixes one case and breaks another: 19 of 42 before and after. The broken one is ordinary work, which you do every day.
</details>

<details><summary>You judge twenty useless changes at p < 0.05. What do you expect?</summary>

Up to one will look different by luck alone, better or worse. This is why you count the rounds, and why some real runs come before all of them.
</details>
