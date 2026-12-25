# 20. New code, old run

**A run sleeps for two days, and meanwhile you deploy. Which program wakes it up?**

`uv run python -m lab.lessons run 20`

The agent pays a bill, sends a text and sets an order. The text goes out, but the answer is lost, so the run sleeps until you say if the text arrived. While it sleeps, program 2 goes live. In it, `text_send` is called `message_send`, and the rules ask for one step more: a receipt after each payment.

## What goes wrong

In variant 1 the newest program takes whatever it finds. The journal has an open call, and nobody in the new program knows its name:

<!-- run 20 1 -->
```text
  • program.released   Program 2 is live: text_send is called message_send now, and each payment needs a receipt
  • program.chosen     Program 2 takes the run. It began with program 1, and program 2 is live
  ✗ worker.crashed     w-2 crashed: lab.programs.DoesNotFit: the journal has an open text_send, and this program has no such tool
  ✗ run.failed         3 workers in a row crashed on this run. It is put aside for a person
  order    ORD-77 is "late", version 3
```

The bill is paid, the text is sent, and the order is never set. Nothing was wrong with the run, and nothing was wrong with the new program. They only did not fit.

Stopping is still the best that program 2 can do here. If it guessed, the text could go out twice.

## How it works

**Save the number of the program with the run.** The first worker writes it down. Each later worker asks for it:

<!-- code lab/programs.py choose -->
```python
conn.execute("INSERT OR IGNORE INTO run_program(run_id, number) VALUES (?, ?)", (run.id, now))
began = conn.execute("SELECT number FROM run_program WHERE run_id = ?", (run.id,)).fetchone()["number"]
may_move = not session.on("program_version") or session.settings.get("patched", False)
number = now if may_move else began
```

In variant 2 the old program ends what it began. It sends no receipt, because its rules never asked for one:

<!-- run 20 2 -->
```text
  • program.chosen     Program 1 takes the run. It began with program 1, and program 2 is live
    result             Settled (a person said it happened). text_send: 200 OK. TEXT to +440001 handed to the network.
    check              Done: 6 of 6 checks hold in the world
```

**Or teach the new program the old names.** That is a patch point: one named place in the new code where an old journal is understood.

<!-- code lab/programs.py tool_for -->
```python
if name in tools:
    return tools[name]
if patched(session):
    return tools.get(program.renamed.get(name, ""))
return None
```

In variant 3 the run moves to program 2, settles the old text, and gets the new step too:

<!-- run 20 3 -->
```text
  • program.chosen     Program 2 takes the run. It began with program 1, and program 2 is live
    result             Settled (a person said it happened). text_send: 200 OK. TEXT to +440001 handed to the network.
    result             mail_send: 200 OK. SENT mail to owner@harbourstreet.example: "Receipt INV-2001"
```

## Open in the trace

- **Step 3, What happened.** The step begins with one program and ends with another worker. The line *program.chosen* says which program that worker runs.
- **Step 4, Context, rules** (variants 2 and 3). Only one of them speaks of a receipt.

## What this does not solve

- Both programs live in one code base here. In real work the old one must stay installed until its last run has ended. Count the runs that still use it.
- A pinned run keeps the old mistakes too. If program 1 has a dangerous fault, you want the patch, or a cancel.
- Only an *open* call breaks here. Between two steps this engine reads the journal as facts, so new rules do no harm. An engine that runs the old code again line by line is stricter: there, one step more is enough to break it.
- A yes is tied to the name of the tool. Rename a tool that needs a yes, and the owner is asked again.

## How real systems do it

- [Agent workflows](https://garden.hwendev.com/ai-infra/temporal-agent-workflows): the history is played again, so the code must take the same path. Versions and patch markers exist for that.
- [Durable runs](https://garden.hwendev.com/ai-infra/durable-runs): the state of a run lives longer than the code that wrote it.

## Questions

<details><summary>Why not wait with the deploy until no run is asleep?</summary>

Some run is always asleep. If a run may wait for days, there is no quiet moment.
</details>

<details><summary>When can the patch point be deleted?</summary>

When no run that began with program 1 is left. That is a question to the table, not to your memory.
</details>

<details><summary>Is a new prompt a new program?</summary>

Yes. It breaks no journal, but the run may change its mind halfway. This is why the prompt is part of the number.
</details>
