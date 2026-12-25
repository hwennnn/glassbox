# 12. Money for one

**Two runs look at the same purse at the same time. Who may spend?**

`uv run python -m lab.lessons run 12`

Two runs share one budget of $0.0550. Each may cost up to $0.0450. There is money for one.

## What goes wrong

In variant 1, each run looks at the purse once, at its start: is my ceiling in there? It counts what it spends afterwards.

<!-- run 12 1 -->
```text
RUN r1 is done after 10 steps, $0.0301 (made-up prices)
RUN r2 is done after 10 steps, $0.0253 (made-up prices)
```

Together $0.0554, out of a purse of $0.0550. (The second is cheaper: it finds its rules already in the cache.) Both looks were right: the purse was full. One after the other, the second would be stopped.

## How it works

Three moves: **reserve** the worst case, spend, **settle** to the real cost.

The worst case is known before the call: the size of the prompt, plus the longest answer allowed. The look and the taking are one statement, so nobody fits in between:

<!-- code lab/policy/budget.py _hold -->
```python
taken = conn.execute(
    "UPDATE session SET budget_reserved = budget_reserved + ?"
    " WHERE id = ? AND budget_used + budget_reserved + ? <= budget_limit",
    (ceiling, session.id, ceiling),
)
if taken.rowcount == 0:
    raise NoMoney(f"{_words(conn, 'session', session.id)}; this run may cost ${ceiling:.4f}")
```

A run sets its whole ceiling aside before its first call. The second run is refused at the door:

<!-- run 12 2 -->
```text
  ✗ budget.refused     Not enough money: the session has $0.0100 free (limit $0.0550…
    check              Done: 8 of 8 checks hold in the world
```

One job finished and one never started, and the limit holds.

Inside the run the same three moves happen for each call. If a worker dies during a call, that call counts at its worst case, because we may have been billed.

**Two more brakes.** Try both here. They are under *Take control*, above the trace: *Stop this run* and *Stop everything*.

- **Cancel** stops one run. Nothing new starts, and what was under way is settled first, so the last words are true.
- **The kill switch** stops everything: no claims, no wake-ups, no next action. Each try of an effect looks at it once more. An action stopped there is saved as *held*: not sent.

<!-- code lab/loop.py Worker.between_phases -->
```python
if settings.stopped(self.conn):
    self._let_go("The kill switch is on")
```

The switch is a row outside the agent. The agent has no tool to change it.

## Open in the trace

- **Step 1 of each run, What happened** (variant 2). One claims the money, the other sees the sum that refused it.
- **Any step, What happened.** The line *send* says how much was set aside.
- Press *Stop this run* during a payment, and read the final line.

## What this does not solve

- A cancel cannot undo. The payments made before it stay made, and the run says how many.
- Between the last look at the switch and the call there is still a gap. It is short, not zero. One request may already be on its way.
- With a real model, the size of the prompt is our estimate and the bill is not. One call can go over the limit. The next one is refused.
- Worst cases are pessimistic. While one run holds money that it will not spend, another one waits. The run cost $0.0301 of its $0.0450.

## How real systems do it

- [Agent budgets](https://garden.hwendev.com/ai-infra/agent-budgets): start only if the worst case fits, then give back the rest.
- [Persistent agents](https://garden.hwendev.com/ai-infra/persistent-agents): stopping one run does not stop an agent that wakes by itself.
- [Agent run API](https://garden.hwendev.com/ai-infra/agent-run-api): asking to cancel does not mean that it has stopped.

## Questions

<details><summary>Would looking twice before each call fix variant 1?</summary>

Not surely. The other run can spend after your second look, too. The look and the taking must be one step.
</details>

<details><summary>Why hold the whole ceiling of the run, and not only its next call?</summary>

Then both runs start, and both may stop halfway. With real work, half done is often worse than not begun.
</details>

<details><summary>Why does the kill switch also stop wake-ups?</summary>

A sleeping run has no process to kill. It would come back tomorrow morning, by itself.
</details>
