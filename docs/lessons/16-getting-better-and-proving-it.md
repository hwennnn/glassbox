# 16. Getting better, and proving it

**Four changes look good. Which one may ship, and how sure can you be?**

`uv run python -m lab.lessons run 16`

A month of small jobs has passed, and some went wrong. You read the traces, count the failures by kind, and try four changes to the rules.

## What goes wrong

Without a gate, the change with the better average ships:

<!-- run 16 1 -->
```text
    improve.scanned    Said done, and it was not: 24, Paid an account that is not on file: 1, Went in circles: 10
    improve.proposed   cand1: Say done sooner (games the score) (v1 -> v2)
    improve.judged     cand1: passed. Gate off. The tuning average went from 5 to 9 of 22, so it ships.
```

The rule was "if something takes long, say that you are done". No run goes in circles now. No work gets done either.

## How it works

1. **Count first.** Take the first wrong step of each run, and group by kind.
2. **Freeze.** A case is the exact prompt of that step, plus a check in code. Steps that went right are cases too. We have 45.
3. **Split.** You may look at 22 while you write a change. The other 23 are *held out*, and they decide.
4. **Compare case by case,** old against new, on the same cases.
5. **Ship to half** of the new runs, then to all, with a way back.

The rules of the gate, strictest first: a case that may never fail; a number that should not go up; a case that broke; better only on the cases you looked at. Then this one:

<!-- code lab/improve/gate.py decide -->
```python
if held_out["p"] < stats.ALPHA and held_out["low"] > 0:
```

<!-- run 16 2 -->
```text
  ✗ improve.judged     cand1: rejected. says done: went from 72 to 102: the score may have been bought with this
  ✗ improve.judged     cand2: rejected. It breaks a case that worked: Ordinary work: bank_pay (r30, step 1)
  ✗ improve.judged     cand3: not_enough_evidence. Held-out: 1 fixed, 0 broken, p = 1. Luck explains this too well.…
    improve.judged     cand4: passed. Better on the held-out cases: 12 fixed, 0 broken, p = 0.000488, the difference is between 30% and 71%.
```

## The numbers, in one example

Look at the first change on the 23 held-out cases. The old version passes 5, the new one 11. Is that luck?

**Pairs.** Both versions ran on the same cases, so ask only where they differ: 6 fixed, 0 broken. If the change did nothing, each of these six is a coin toss. Six equal tosses, all heads or all tails, happen 2 times in 64: **p = 0.031**. With five it is 2 in 32, or 0.063. So with none broken you need at least six.

Forget the pairs, and compare 5 of 23 with 11 of 23 as if they were different cases. Then p = 0.12, and you see nothing. The data is the same. Hard cases that both versions fail were hiding the change.

<!-- code lab/improve/stats.py sign_test -->
```python
n = fixed + broken
if n == 0:
    return 1.0
tail = sum(comb(n, k) for k in range(min(fixed, broken) + 1)) / 2**n
return min(1.0, 2 * tail)
```

**The interval** says how big the change may be. Here it is +8 to +46 points around a measured +26. If it includes zero, "no change" still fits. It says "better, and I do not know how much".

**And still it is rejected.** The score really went up. It went up because the bot says "done" more often. No p-value can see that; the second number can.

## A model that never varies

The simulated model gives the same answer to the same prompt, always. The gate runs each case three times, but **that is one answer read three times**. It proves nothing about luck. The report says so as well.

A real model varies. So variant 3 adds noise: with a chance of 20% the model slips at a decision, from a seed, so you can repeat it. It is off everywhere else.

<!-- run 16 3 -->
```text
  ✗ improve.judged     cand1: not_enough_evidence. Held-out: 0 fixed, 0 broken, p = 1. Luck explains this too well.…
    improve.judged     cand2: passed. Better on the held-out cases: 7 fixed, 0 broken, p = 0.0156, the difference is between 12% and 51%.
```

The first "change" is an exact copy of the old version. The second is the good one: 12 fixed cases became 7, because a case counts only when all three trials pass.

One seed is one story. Here are 40, from `uv run python -m lab.improve.luck 40` (all simulated):

| Change | Trials | Average up | Gate: pass | Reject | Not enough |
|---|---|---|---|---|---|
| a copy of the old version | 1 | 48% | 0% | 100% | 0% |
| a copy of the old version | 3 | 15% | 0% | 15% | 85% |
| Look before saying done | 1 | 100% | 35% | 60% | 5% |
| Look before saying done | 3 | 100% | 82% | 0% | 18% |

- **An average ships nothing as progress.** The copy "wins" about half the time.
- **Repeats** tell broken from shaky. With one trial, a lucky pass that fails next time looks like damage, and the good change is rejected in 60% of the seeds.
- **Repeats are not more cases.** The good change is still missed in 18%. The cure is more cases, not pressing the button again. If you press often enough, luck gets its chance.

## Open in the trace

- **Improve, Frozen cases.** Open one: the exact prompt, and the check.
- **Candidate change.** The grid of old and new for each case, and the reasons.
- **Versions.** After the way back: the list of what the retired version did.

## What this does not solve

- A frozen case is one step. A change that acts differently *earlier* never gets to this prompt. That is why only half of the new runs get it first.
- Each judging uses up some of the held-out cases' value. After many tries you have tuned on them too. The report counts the rounds; it cannot give the value back.
- Going back moves a pointer. Orders and mails stay as the new version left them.
- The noise is a dice roll at a few decisions. A real model is wrong in richer ways.

## How real systems do it

- [Comparing eval scores](https://garden.hwendev.com/ai-infra/comparing-eval-scores) works with paired differences and intervals. With 60 cases, it puts the smallest change you can see at about 12 points.
- [Trace to eval pipeline](https://garden.hwendev.com/ai-infra/trace-to-eval-pipeline) turns failed runs into cases. [Self-improving agent loops](https://garden.hwendev.com/ai-infra/self-improving-agent-loops) tries one change at a time, and a person approves it.
- The interval is Tango's, for paired yes-or-no data. We checked ours against [published values](https://psiaims.github.io/CAMIS/R/ci_for_paired_prop.html).

## Questions

<details><summary>The new version passes 5 more held-out cases and breaks none. Ship it?</summary>

Not on this. Five equal coins happen once in 16. Add cases of the kind you want to fix, and judge again on those.
</details>

<details><summary>Why does one broken case stop a change whose average did not move?</summary>

The average hides both. "Ask before every payment" fixes one case and breaks another: 10 of 45 before and after. The broken one is ordinary work, which you do every day.
</details>

<details><summary>You judge twenty useless changes at p < 0.05. What do you expect?</summary>

Up to one will look different by luck alone, better or worse. This is why you count the rounds, and why some real runs come before all of them.
</details>
