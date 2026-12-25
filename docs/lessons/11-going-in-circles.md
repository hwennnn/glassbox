# 11. Going in circles

**The heartbeat is perfect and the tokens burn. How do we notice that nothing moves?**

`uv run python -m lab.lessons run 11`

The job: find a delivery note number. The search has nothing, and answers: "No results. Try a different query." So the agent tries different words. And again.

## What goes wrong

With only a step limit, it ends after 25 steps with nothing in its hands:

<!-- run 11 1 -->
```text
    decide             I try other words. It asks for: doc_search
    result             doc_search: No results. Try a different query.
    check              Go on. 3 step(s) in a row without anything new
RUN r1 is failed after 25 steps, $0.0388 (made-up prices)
```

The worker was healthy all the time. Every lease was renewed.

## How it works

**Stuck.** Comparing the calls would miss it, because no two are equal. We compare the *answers*. Each result gets a hash, and a step that adds no new hash is an idle step:

<!-- code lab/heal/stuck.py idle_after -->
```python
return 0 if len(state.seen) > seen_before else state.idle_steps + 1
```

<!-- code lab/heal/stuck.py verdict -->
```python
if idle < cfg["idle_limit"]:
    return "ok"
return "nudge" if nudges < cfg["nudge_limit"] else "person"
```

After three idle steps, the agent is told the facts. If that does not help, a person is asked.

<!-- run 11 2 -->
```text
  ✗ check              STUCK: the last 3 steps brought nothing new. You called doc_search 3 times and the answer never changed. Do something different, or ask the owner.
    decide             Searching does not work. I look at the order itself. It asks for: order_get, supplier_list
RUN r1 is done after 10 steps, $0.0265 (made-up prices)
```

Reading ten different documents is not stuck: each one is new. Writing notes to itself does not count as progress.

**Circuit breaker.** In variants 3 and 4 the order service is down for hours. Retries help with a hiccup; against a dead service they are only noise. The breaker counts faults per service. Half of the last calls failed: it **opens**, and calls are not sent. After a while one **probe** goes through. If it works, and a second one too, the breaker closes.

<!-- code lab/heal/breaker.py may_call -->
```python
if row["state"] == "open" and clock.now(ctx.conn, ctx.session.id) >= row["opened_at"] + cfg["breaker_seconds"]:
    _set(ctx, service, "half_open", "one probe may go through", probe_wins=0)
    return True
return row["state"] == "half_open"
```

Without the breaker, 12 calls hit the dead service. With it, 6, and the agent gets an answer that it can act on:

<!-- run 11 4 -->
```text
  ✗ result             order_get: NOT SENT: the orders service keeps failing, so calls are held back for a while.
    decide             The service is not answering. I will come back in an hour. It asks for: wait
```

## Open in the trace

- **Step 4, What happened** (variant 2). The verdict. Then **step 5, Context**: the note is there, and the plan changes.
- **Steps 5, 7 and 9, Actions** (variants 3 and 4). Count the attempts.

## What this does not solve

- An agent can bring in new things for ever and still be on the wrong road. New is not the same as useful. The step limit and the budget are the last net.
- A clock inside an answer makes each answer look new.
- In variant 3 the breaker still counts and the trace says "open". Only its use is switched off.

## How real systems do it

- [Scenario evals](https://garden.hwendev.com/ai-infra/agent-scenario-evals) counts steps without progress. Count new evidence as well as milestones, or honest reading looks like idling.
- [Always-on agents](https://garden.hwendev.com/ai-infra/always-on-agents): a watchdog that asks about progress, not only about life.
- Breakers: [the short text](https://martinfowler.com/bliki/CircuitBreaker.html), and [the three states](https://learn.microsoft.com/en-us/azure/architecture/patterns/circuit-breaker). One large cloud [is careful with them](https://aws.amazon.com/builders-library/timeouts-retries-and-backoff-with-jitter/): they add a mode that is hard to test. It limits retries instead.

## Questions

<details><summary>Why tell the agent facts, and not "try harder"?</summary>

It believes that it is trying something new. That the answer never changed is the part it did not notice.
</details>

<details><summary>Should a refusal such as "not enough money" open the breaker?</summary>

No. The service works fine. Only faults of the service count.
</details>

<details><summary>Why do retries wait a random time?</summary>

Else all callers that failed together come back together, and knock the service over again.
</details>
