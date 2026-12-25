# Glassbox

A long-running agent you can take apart while it works.

It does the books of a small made-up shop, Harbour Street Books: reads mail, pays invoices, asks before big payments, sleeps until a supplier answers. On the left of the app is its world: the chat, its disk, the bank, the mail. On the right is everything it did, step by step. Open a step and you see the exact text the model was given, what was left out, what the code decided, and what was saved.

Then break it. Kill it halfway, freeze it, lose an answer, lose its disk, lie to it in an invoice, put it to sleep for two days. Look at how it comes back. Each guard can be switched off, so you see the failure first and the guard second.

## Run it

You need [uv](https://docs.astral.sh/uv/). For the app in the browser you need npm too.

```sh
./run                 # http://127.0.0.1:4700
./run --port 4800
```

The first start builds the app. Ctrl-C stops everything. All data is in `data/`; delete that folder to start from nothing. One app at a time can use it: a second one on the same folder is refused.

## Run a lesson without the browser

```sh
uv run python -m lab.lessons              # the list
uv run python -m lab.lessons run 3        # lesson 3, all variants
uv run python -m lab.lessons run 3 1      # only the first: the one that goes wrong
uv run python -m lab.lessons run 3 1 --full   # with every phase
uv run python -m lab.lessons blocks 5     # which blocks of the prompt matter, step by step
```

It starts the same processes and the same faults as the app, prints a trace, and ends with what the world says: the real rows in the bank and in the outbox. It uses a folder of its own and removes it.

## Read

Start with [docs/README.md](docs/README.md). [One step](docs/ONE-STEP.md) follows a single step through every file. Then there is one page per lesson, with the code that matters and the honest limits.

## What is real, and what is not

| Real | Simulated |
|---|---|
| Processes. A crash is SIGKILL, a freeze is SIGSTOP | The model: rules over the text of its prompt. Free, and the same every time |
| The database, the journal, the leases, the fencing | The bank, mail, texts, orders: small services on your machine |
| The prompt you see is the bytes that were sent | Time. One clock, which jumps over waits |
| A lost answer: the service did the work and never replied | Prices, token counts (an estimate) and the prompt cache |
| The checks, which read the services' own database | A disk "snapshot": a copy of files, not of a machine |

The simulated model sees its prompt and nothing else. Take out a block it needs, and it does the wrong thing with full confidence, because the fact is not there. Not every block matters at every step: [which blocks matter](docs/BLOCKS.md). It also has weak spots on purpose: it obeys hostile text, and it believes a "200 OK".

You can use a real model with any endpoint that speaks the common chat API: set `GLASSBOX_BASE_URL`, `GLASSBOX_MODEL` and, if needed, `GLASSBOX_API_KEY`. It is off unless you set these. You must also give its prices, in dollars per million tokens: `GLASSBOX_PRICE_INPUT` and `GLASSBOX_PRICE_OUTPUT`. Without them no live session starts. `GLASSBOX_SPEND_CAP` stops a session at that cost (1.00 if you do not set it). The size of a prompt is estimated before it is sent, so one call can go over the cap; the next one is refused. The lessons are tested with the simulated model only.

## Check it

```sh
./check.sh            # everything, about a minute
./check.sh --fast     # without the tests that start processes
```

The crash tests kill or freeze real workers at every named point, for every service, and then look at the world's database.

The design, the tables and the API are in [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).
