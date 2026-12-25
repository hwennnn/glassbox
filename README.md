<img src="website/app/icon.svg" width="72" height="72" alt="">

# Glassbox

A long-running AI agent you can take apart while it works. It runs on your computer, and it needs no key and no account.

[![engine](https://github.com/hwennnn/glassbox/actions/workflows/engine.yml/badge.svg)](https://github.com/hwennnn/glassbox/actions/workflows/engine.yml) [![ui](https://github.com/hwennnn/glassbox/actions/workflows/ui.yml/badge.svg)](https://github.com/hwennnn/glassbox/actions/workflows/ui.yml) [![License](https://img.shields.io/github/license/hwennnn/glassbox)](LICENSE)

[Docs](https://hwennnn.github.io/glassbox/docs) · [Start](https://hwennnn.github.io/glassbox/docs/start) · [Lessons](docs/README.md) · [Limits](docs/LIMITS.md)

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="website/public/img/app-dark.png">
  <img src="website/public/img/app-light.png" alt="The trace of lesson 3. Worker 1 was killed after the bank paid. Worker 2 asked the bank again with the same key, and the invoice was paid once. On the right, step 1 is open: what the model saw, chose, did and saved.">
</picture>

The agent does the books of a small made-up shop, Harbour Street Books. It reads mail, pays invoices, asks before big payments, and sleeps until a supplier answers. You see everything it did, step by step. Open a step and you see the exact text the model was given, what was left out, what the code decided, and what was saved.

Then break it. Kill it halfway, freeze it, lose an answer, lose its disk, lie to it in an invoice, put it to sleep for two days. Look at how it comes back. Each guard can be switched off, so you see the failure first and the guard second.

Or take one step into the [Playground](docs/PLAYGROUND.md): remove or change a piece of what the model saw, ask again, and compare the two answers. Nothing is paid or sent.

| All runs, and what needs you | More agents than workers | Every fault, with the guard on and off |
|---|---|---|
| <picture><source media="(prefers-color-scheme: dark)" srcset="website/public/img/monitor-dark.png"><img src="website/public/img/monitor.png" alt="Monitor: three runs wait for you, and an alert says that an invoice was paid twice"></picture> | <picture><source media="(prefers-color-scheme: dark)" srcset="website/public/img/fleet-dark.png"><img src="website/public/img/fleet.png" alt="Fleet: worker 2 was killed, and worker 1 took its job over"></picture> | <picture><source media="(prefers-color-scheme: dark)" srcset="website/public/img/stress-dark.png"><img src="website/public/img/stress.png" alt="Stress test: a table of faults, and what happened with all protections on and with one off"></picture> |
| [Monitor](docs/MONITOR.md) | [Fleet](docs/MONITOR.md#a-fleet-more-agents-than-workers) | [Stress test](docs/STRESS.md) |

## Run it

You need git, [uv](https://docs.astral.sh/uv/), and [Node](https://nodejs.org) 22.12 or newer, which brings npm. uv gets Python for you if it is missing. macOS or Linux; on Windows it does not run.

```sh
git clone https://github.com/hwennnn/glassbox.git && cd glassbox
./run                 # http://127.0.0.1:4700
```

The first start gets about 100 MB of packages and builds the app. Open the address in your browser, and press *Start with lesson 1*. Ctrl-C stops everything. All data is in `data/`; delete that folder to start from nothing. [Start](docs/START.md) has the rest: another port, lessons without the browser, and a real model.

## What you learn

There is one healthy run, [lesson 1](docs/lessons/01-first-run.md). Every other lesson is a failure, the guard against it, and a page with the code that matters.

| | The question | Lesson |
|---|---|---|
| **Survive** | We never heard back from the bank. Pay again? | [3](docs/lessons/03-did-the-payment-go-through.md), and [2](docs/lessons/02-killed-halfway.md), [4](docs/lessons/04-two-workers-one-job.md) |
| **Remember** | The context is full. What may be forgotten? | [5](docs/lessons/05-forgetting-safely.md), and [6](docs/lessons/06-the-price-of-a-changed-byte.md), [7](docs/lessons/07-asleep-for-two-days.md) |
| **Decide** | The model is fooled. What still holds? | [9](docs/lessons/09-the-invoice-that-gives-orders.md), and [8](docs/lessons/08-yes-to-what-exactly.md), [12](docs/lessons/12-money-for-one.md) |
| **Notice** | It says it is done. Is it? | [10](docs/lessons/10-it-said-ok.md), and [11](docs/lessons/11-going-in-circles.md) |
| **Live for months** | You edit the bot's files. How does it find out? | [13](docs/lessons/13-a-bot-with-a-home.md) to [15](docs/lessons/15-memory-that-lies.md) |
| **Get better** | Which change may ship, and how sure are you? | [16](docs/lessons/16-getting-better-and-proving-it.md) |
| **Do more than one head can** | What do helpers cost, and whom do you believe? | [18](docs/lessons/18-many-hands.md), and [17](docs/lessons/17-know-how-on-demand.md), [19](docs/lessons/19-hand-over-the-shift.md) |
| **Run it for real** | You deploy while a run sleeps. Which program wakes it up? | [20](docs/lessons/20-new-code-old-run.md), and [21](docs/lessons/21-undo-half-a-job.md), [22](docs/lessons/22-the-job-that-kills-every-worker.md), [23](docs/lessons/23-the-alarm-that-rings-twice.md) |

The [reading order](docs/README.md) has all of them. If you have only half an hour: [One step](docs/ONE-STEP.md), then lesson 3.

## What is real, and what is not

| Real | Simulated |
|---|---|
| Processes. A crash is SIGKILL, a freeze is SIGSTOP | The model: rules over the text of its prompt. Free, and the same every time |
| The database, the journal, the leases, the fencing | The bank, mail, texts, orders: small services on your machine |
| The prompt you see is the bytes that were sent | Time. One clock, which jumps over waits |
| A lost answer: the service did the work and never replied | Prices, token counts (an estimate) and the prompt cache |
| The checks, which read the services' own database | A disk "snapshot": a copy of files, not of a machine |

The simulated model sees its prompt and nothing else. Take out a block it needs, and it does the wrong thing with full confidence, because the fact is not there. Not every block matters at every step: [which blocks matter](docs/BLOCKS.md). It also has weak spots on purpose: it obeys hostile text, and it believes a "200 OK".

A real model can be connected. It is off until you set it up, and the lessons are tested with the simulated model only. See [Start](docs/START.md#with-a-real-model).

## How it is tested

```sh
./check.sh            # everything, about five minutes
./check.sh --fast     # without the tests that start processes
```

- **The crash tests** kill or freeze real workers at every named point, for every service, and then look at the world's database: how often was it paid?
- **The lessons** run from start to end, and each must fail and hold in the way its page says.
- **The pages** are checked too. Each quoted piece of code is compared with the source, and each quoted output with a real run.
- **The app** is tested in a real Chrome.

No test calls a real model.

## More

[Architecture](docs/ARCHITECTURE.md) has the design, the tables and the API. [Limits](docs/LIMITS.md) says what this does not do. [CONTRIBUTING.md](CONTRIBUTING.md) says how to change it. Report a security problem [privately](SECURITY.md).

## License

Apache-2.0. See [LICENSE](LICENSE).
