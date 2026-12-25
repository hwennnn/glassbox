# 1. First run

**What does a long-running agent do all day, and what is in its head at each step?**

`uv run python -m lab.lessons run 1`

The job: close March for a small shop. Read the mail, pay six invoices, chase a late order, report on Monday. Nothing is switched off here. See the healthy run first; the next eleven lessons break it.

## What happens

The window is small on purpose, 6,000 tokens, so it fills up. At step 14 three things meet:

<!-- run 1 1 -->
```text
r1 step 14  Fri 27 Mar 08:00:52
    compact            4052 -> 2332 tokens. 7 of 7 exact facts still in the prompt
    decide             INV-205 from Lantern Press is due, so I pay £640.00. It asks for: file_append, bank_pay
  • gate               bank_pay: ask, because £640.00 is over £400.00: the owner decides. nobody was asked yet
    check              Waiting for a person. No worker, no tokens
```

Then the process ends. The run is now only rows in a database. Your yes makes it ready again, and a new process carries on.

## How it works

The model has no memory. It gets a text and gives back a text. Everything that feels like a mind is the loop around it:

1. Rebuild the state from the journal.
2. Deliver what is new: your words, a wake-up.
3. Build the prompt, send it, save the answer.
4. For each action it asks for: check it, do it, save the result.
5. Look at the world, then choose: go on, sleep, ask, or stop.

<!-- code lab/loop.py Worker.step -->
```python
# Read the journal again at each step: the state is always the fold, never something we remember.
self.state = fold(journal.read(self.conn, self.run.id))
seen_before = self._seen_before_step()
try:
    self.deliver()
    reply = self.think()
    then = self.act(reply)
...
self.checkpoint(reply)
self.check(then, seen_before)
```

The prompt is built again for every call, from blocks. Things that never change come first, things that always change come last. [One step](../ONE-STEP.md) follows a single step through all of it.

## Open in the trace

- **Step 10, Context.** The blocks are the exact text that was sent. Each says why it is there. Look at what was left out, too.
- **Step 14, Context.** One summary stands where nine steps were. The pinned facts below it are not part of the summary.
- **Step 23, What happened.** It sleeps until the supplier writes. Step 24 is two simulated days later, in another process.

## What this does not solve

The model here is simulated: rules over the text of the prompt, free and always the same. The loop, the crashes and the database are real. Our model takes four habits from its rules, and each block matters only in some steps: [which blocks matter](../BLOCKS.md). A real model fails in more ways than ours, so a green run here says something about the loop and nothing about how clever an agent is.

## How real systems do it

- State, context and memory are three things: [State, context and memory](https://garden.hwendev.com/ai-infra/state-context-and-memory). Its list of layers is an order of importance. For placement in the prompt, use stable first, as in [lesson 6](06-the-price-of-a-changed-byte.md).
- Clients create a run, then follow its events: [Agent run API](https://garden.hwendev.com/ai-infra/agent-run-api).
- One run as a record you can query: [Trajectories as data](https://garden.hwendev.com/agent-infra-engineering/trajectories-as-data).

## Questions

<details><summary>Where is the agent while it waits for your yes?</summary>

Nowhere. There is a row with the state `needs_you`, an open approval, and the journal.
</details>

<details><summary>Why build the whole prompt again each time, and not keep a list of messages in memory?</summary>

A list in memory dies with the process. Built from the journal, any process gets the same prompt, and you can prove that it is the same.
</details>

<details><summary>Is the checkpoint after each step needed to go on after a crash?</summary>

No. The journal alone can rebuild the state. The checkpoint is a shortcut for people and forks.
</details>
