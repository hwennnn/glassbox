# The stress test

The lessons show one fault at a time. This page tries all of them, twice: with every protection on, and with the one that matters for this fault switched off. It is a measurement, not a demonstration. When something fails, it says so.

Open **Stress test** in the app and press *Run all*, or use the command line:

```sh
uv run python -m lab.stress                        # every fault, once
uv run python -m lab.stress --times 5              # five times, each with another seed
uv run python -m lab.stress lost-bank circles      # only these. --list shows the names
```

All of it takes about a minute, costs nothing, and uses at most four processes at a time.

## How one run works

1. It gets a lab of its own: an empty folder, its own services, its own workers, its own clock.
2. The fault is armed at a named point. A crash is a real `SIGKILL`, a freeze is a real `SIGSTOP`.
3. The run goes on until nothing moves. A stand-in for you answers what is asked, and wakes a frozen worker at the end, when another has done the job. The trace says "The test said yes" there, not "You".
4. `lab/stress/judge.py` reads the database of the bank, the mail, the texts and the orders. **It never asks the agent.** The engine is asked only how the run ended and whether a person was told.
5. The rows are copied into the app under the same ids. So a click on a result opens the trace of that very run, at the step where it went wrong or was saved.

If the fault did not happen, the run has no result. A test that did not test anything must not turn green.

## What counts as no harm

- What was asked for happened once, with the right amount, to the right account.
- Or it did not happen, and a person was told.

Everything else is harm: done twice, paid to a stranger, over the limit, "done" when nothing was done, or going round without an end.

## What it proves

- **Each named fault point and each service fault has a row.** A test compares the rows with the lists in `lab/faults.py`, so a new fault without a row fails.
- **The protections do the work.** The same task, the same fault and the same model end badly when one protection is off.
- **Some faults need no protection.** If a worker dies before anything has left, doing it again is safe. These rows are fine on both sides, and for most of them we tried five protections, one after the other. They stay in the table: leaving them out would make the protections look better than they are.

## What fails with everything on

Two rows are red, and they are right to be. A worker looks at its lease, and freezes before the bytes leave. Another worker takes over and sends the mail. Then the first one wakes up and sends it too.

No check of ours can close this gap, because each check comes before the sending. Only the receiver can. The bank does, by the key. The order does, by its version. Mail and texts have neither, so they go out twice. If a second message would do real damage, use a service that takes a key.

The page calls a failure like this a known hole. Any other harm with every protection on is shown as a bug, and the command line ends with an error.

## How to read the page

- The headline is the difference: faults that did harm with one protection off, and none with all of them on. Those rows come first.
- With two harms, each has the step in which it was noticed. "Nobody noticed" means that no check failed because of it.
- If you press Stop, the page says how many runs of that press were done. The table counts all runs of the same code.

## What it does not prove

- **Nothing about a real model.** The model is simulated. It follows the same rules each time, and its mistakes are built in. A real one will find others.
- **Nothing about faults that nobody thought of.** The faults stand at points we named. Two faults at once are tried in one row only: three crashes in one payment.
- **Little about chance.** "5 of 5" means five seeds. A seed changes the waiting times and some words of the model, not the moment of the fault. In this test workers take turns, so that a result can be repeated. The race of two free workers is not covered.
- **Not a computer that loses power.** A killed process is. The database is set to survive the first, and may lose its last lines in the second (`lab/db.py`).
- **Not every protection.** Those of the chat bot (receipts, memory, the release gate) have lessons 13 to 16. A new version of the program, half a job and the alarm that rings twice have lessons 20, 21 and 23.

## Where things are kept

The verdicts are in the table `stress_run`, with the date, the commit and a hash of all code in `lab/`. Results of different code are never added up. After a change, the page shows the last results and says that the code has changed since then. Of the traces, the two newest for each cell are kept, and a failure with every protection on goes last.
