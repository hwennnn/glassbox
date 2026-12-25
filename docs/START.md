# Start

You need git, [uv](https://docs.astral.sh/uv/), and [Node](https://nodejs.org) 22.12 or newer, which brings npm. uv gets Python for you if it is missing. There is no key to get and nothing to pay: the model is simulated.

```sh
git clone https://github.com/hwennnn/glassbox.git
cd glassbox
./run
```

Open `http://127.0.0.1:4700`. The first start gets about 100 MB of packages and builds the app, so it takes a little longer. Ctrl-C stops everything.

- **Another port:** `./run --port 4800`.
- **Start from nothing:** stop it and delete the folder `data/`. Everything it knows is in there.
- **Two at once:** one app at a time can use a folder. A second one is refused.

## Your first ten minutes

1. Press **Start with lesson 1**, and then **One step** a few times. Each step is one call to the model and what followed from it.
2. Open a step. Look at the exact text the model was given, and what was left out.
3. Open lesson 3. In its first variant the bank pays twice. In the second a guard is on, and it pays once.
4. Read [One step](ONE-STEP.md), then the page of [lesson 3](lessons/03-did-the-payment-go-through.md).

## Without the browser

```sh
uv run python -m lab.lessons              # the list
uv run python -m lab.lessons run 3        # lesson 3, all variants
uv run python -m lab.lessons run 3 1      # only the first: the one that goes wrong
uv run python -m lab.lessons run 3 1 --full   # with every phase
uv run python -m lab.lessons blocks 5     # which blocks of the prompt matter, step by step
```

It starts the same processes and the same faults as the app, prints a trace, and ends with what the world says: the real rows in the bank and in the outbox. It uses a folder of its own and removes it.

## With a real model

This costs money, and it is off until you set it up. Any endpoint works that speaks the common chat API:

| Variable | What it is |
|---|---|
| `GLASSBOX_BASE_URL` | The address of the endpoint |
| `GLASSBOX_MODEL` | The name of the model |
| `GLASSBOX_API_KEY` | The key, if the endpoint needs one |
| `GLASSBOX_PRICE_INPUT`, `GLASSBOX_PRICE_OUTPUT` | Dollars per million tokens. Without them no live session starts |
| `GLASSBOX_SPEND_CAP` | A session stops at this cost, in dollars. 1.00 if you do not set it |

The size of a prompt is estimated before it is sent, so one call can go over the cap. The next one is refused.
