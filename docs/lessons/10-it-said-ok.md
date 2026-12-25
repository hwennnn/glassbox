# 10. It said OK

**The mail server said 200 OK. The agent says it is done. Is it?**

`uv run python -m lab.lessons run 10`

The job is one mail. The mail server answers "200 OK, sent" and does nothing.

## What goes wrong

<!-- run 10 1 -->
```text
    result             mail_send: 200 OK. SENT mail to accounts@dockside.example: "We pay on Friday"
    check              Done, because the agent says so. Nobody looked
WHAT THE WORLD SAYS
  nothing happened
```

The agent did not lie. 200 OK is all it ever saw. Asking it "are you sure?" gets a yes.

## How it works

"Finish" is a claim. Before the run starts, we write down what must be true at the end: one mail to this address, with these words. When the agent says that it is done, code reads the outbox, not the agent's story:

<!-- code lab/heal/evaluator.py _mail -->
```python
hits = [m for m in world["outbox"] if m["recipient"] == c["to"] and c.get("about", "") in m["subject"] + m["body"]]
...
return Finding(
    len(hits) == wanted,
    f"a mail to {c['to']}{about} is in the outbox, {wanted} in all",
    f"{len(hits)} there",
    mendable=len(hits) < wanted,
)
```

What it finds goes back to the agent as facts: what should be there, and what is.

<!-- run 10 2 -->
```text
  ✗ check              The agent claimed to be done. 1 of 4 checks fail: NOT DONE: a mail to accounts@dockside.example is in the outbox, 1 in all. Found: 0 there.
    deliver            NOT DONE: a mail to accounts@dockside.example is in the outbox, 1 in all. Found: 0 there.
    check              Done: 4 of 4 checks hold in the world
```

Look at `mendable`. A missing mail can be sent. A mail that went out twice cannot be taken back, so there a person is asked at once.

Mending has a limit as well. After two repairs, it is your turn:

<!-- run 10 3 -->
```text
  • approval.asked     A1: I tried 2 repair(s) and it is not right. NOT DONE: a mail to accounts@dockside.example is in the outbox, 1 in all. Found: 0 there. What now? Begin…
```

You can end it there: an answer that begins with "accept", such as "Accept it as it is", lets the run finish as it is. Code reads that word, not the model. Any other answer is advice, and the checks still count.

Some checks run after every step that touched the world, not only at the end: nothing is paid twice, money goes only to known accounts. That is why other lessons stop with "a rule is broken" in the middle of a run.

Do not mix this up with a **retry**. A retry repeats a call that surely did not happen, after a growing wait. A repair happens later, when the result looked fine and the world does not.

## Open in the trace

- **Step 2, What happened** (variant 2). The claim, then the finding, one below the other.
- **Step 3, Context.** The finding is a new block, and it is the reason why the model tries again.
- **Mail sent, on the left.** Look at it before and after step 3.

## What this does not solve

- The checks are only as good as you write them. "One mail with these words" passes even if the rest of the mail is rude.
- Some jobs have no hard check: is this a good summary? There you need a second model or a person, and both can be wrong.
- If the outbox itself lies, we believe it.

## How real systems do it

- [Long-running harness](https://garden.hwendev.com/ai-infra/long-running-harness): agree on what done means before the work starts, and keep the judge apart from the worker.
- [Scenario evals](https://garden.hwendev.com/ai-infra/agent-scenario-evals): grade the state of the world, and check rules after each step. A right end can hide a bad path.

## Questions

<details><summary>Why must the checks be written before the run?</summary>

Written afterwards, they tend to describe what was done, not what was asked for.
</details>

<details><summary>Why does the judge not see the agent's reasoning?</summary>

A good story is convincing. The judge has one question: is the mail there?
</details>

<details><summary>Could the repair send the mail twice?</summary>

Yes, if the outbox shows a mail late. Ours shows it at once. With a slow one, wait before you judge.
</details>
