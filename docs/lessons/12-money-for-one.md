# 12. Money for one

**Two runs look at the same purse at the same time. Who may spend?**

`uv run python -m lab.lessons run 12`

Two runs share one budget of $0.0460. Each may cost up to $0.0450. There is money for one.

## What goes wrong

In variant 1, each run looks at the purse before a call, and counts after it:

<!-- run 12 1 -->
```text
  ✗ budget.refused     Not enough money: the session has $-0…
```

The purse is below zero, and as a rule *both* runs die half done. Everything was checked. But between the look and the bill the other run spent too. (The exact numbers change from run to run: these are two real processes in a race.)

## How it works

Three moves: **reserve** the worst case, spend, **settle** to the real cost.

The worst case is known before the call: the size of the prompt, plus the longest answer allowed. The look and the taking are one statement, so nobody fits in between:

<!-- code lab/policy/budget.py _hold -->
```python
taken = conn.execute(
    "UPDATE session SET budget_reserved = budget_reserved + ?"
    " WHERE id = ? AND budget_used + budget_reserved + ? <= budget_limit",
    (run.budget_limit, session.id, run.budget_limit),
)
if taken.rowcount == 0:
    raise NoMoney(f"{_words(conn, 'session', session.id)}; this run may cost ${run.budget_limit:.4f}")
```

A run sets its whole ceiling aside before its first call. The second run is refused at the door:

<!-- run 12 2 -->
```text
  ✗ budget.refused     Not enough money: the session has $0.0010 free (limit $0.0460…
    check              Done: 8 of 8 checks hold in the world
```

One job finished and one never started. That is better than two halves.

Inside the run the same three moves happen for each call. If a worker dies during a call, that call counts at its worst case, because we may have been billed.

**Two more brakes.** Try both here.

- **Cancel** stops one run. Nothing new starts, and what was under way is settled first, so the last words are true.
- **The kill switch** stops everything: no claims, no wake-ups, no next action.

<!-- code lab/loop.py Worker.between_phases -->
```python
if settings.stopped(self.conn):
    self._let_go("The kill switch is on")
```

The switch is a row outside the agent. The agent has no tool to change it.

## Open in the trace

- **Step 1 of each run, What happened** (variant 2). One claims the money, the other sees the sum that refused it.
- **Any step, What happened.** The line *send* says how much was set aside. The tab *Saved* says what it really cost.
- Press *Cancel* during a payment, and read the final line.

## What this does not solve

- A cancel cannot undo. The payments made before it stay made, and the run says how many.
- Between the last look at the switch and the call there is still a gap. It is short, not zero.
- Worst cases are pessimistic. While one run holds money that it will not spend, another one waits. The run cost $0.0301 of its $0.0450.
- Prices are made up, and tokens are our own estimate.

## How real systems do it

- [Agent budgets](https://garden.hwendev.com/ai-infra/agent-budgets): start only if the worst case fits, then give back the rest. It also has the formula.
- [Persistent agents](https://garden.hwendev.com/ai-infra/persistent-agents): stopping one run does not stop an agent that wakes by itself. Put the switch outside.
- [Agent run API](https://garden.hwendev.com/ai-infra/agent-run-api): asking to cancel does not mean that it has stopped.

## Questions

<details><summary>Would looking twice before each call fix variant 1?</summary>

No. The other run can spend after your second look, too. The look and the taking must be one step.
</details>

<details><summary>Why hold the whole ceiling of the run, and not only its next call?</summary>

Then both runs start, and both may stop halfway. With real work, half done is often worse than not begun.
</details>

<details><summary>Why does the kill switch also stop wake-ups?</summary>

A sleeping run has no process to kill. It would come back tomorrow morning, by itself.
</details>
