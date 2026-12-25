# Contributing

Thank you for helping. Glassbox has one maintainer, who reviews in spare time. For more than a small fix, open an issue first. [SUPPORT.md](SUPPORT.md) says where to ask. The [code of conduct](CODE_OF_CONDUCT.md) applies everywhere in the project. Report a security problem [privately](SECURITY.md).

## Set up

You need [uv](https://docs.astral.sh/uv/) and Node 24 with npm. `./run` starts the app and gets what is missing. `./run --port 4800` leaves your other one alone.

## Check a change

```sh
./check.sh            # everything
./check.sh --fast     # format, lint, types and the quick tests
```

One part at a time:

| What | Command |
| --- | --- |
| Python: format, lint, types | `uv run ruff format --check . && uv run ruff check . && uv run mypy` |
| Python tests | `uv run pytest`, or one file: `uv run pytest tests/test_money.py` |
| One part of eight, as in CI | `uv run pytest --shard 1/8` |
| UI: types and unit tests | `cd ui && npm run types && npm test` |
| UI in a real Chrome, on a stand-in for the server | `cd ui && npm run e2e` |
| UI in a real Chrome, on the real lab | `cd ui && npm run e2e:real` |
| The docs site, with its links | `cd website && npm ci && npm run lint && npm run build` |

No test calls a real model or needs a key.

## Rules of the lab

- **Nothing is faked for show.** A crash is SIGKILL on a real process. The screen shows what the event log says.
- **A test asks the world.** Look at the rows in the bank and in the outbox, not only at the trace.
- **Every guard can be switched off**, so that the failure is seen first.
- **Honest words.** Never "exactly once".

[Architecture](docs/ARCHITECTURE.md) is the contract between the parts. Change it in the same commit as the code.

## A new lesson

A lesson is a file in `lab/lessons/` and a page in `docs/lessons/`. The page starts with the title and the question in bold, and has three questions at the end. Each quoted block has a marker above it that says where it is from: a function, or a run. `tests/test_docs.py` compares them with the source, and says what is wrong.

The docs site is made from the same files. `website/scripts/pages.mjs` turns them into pages, so a new lesson is on the site without another change.

## Pull requests

Keep it small: one change, and a test that fails without it. Keep it a draft while it is changing, because CI does not run on a draft. Run the checks before you push.

| Workflow | Runs when | What it does |
| --- | --- | --- |
| `engine.yml` | `lab/`, `tests/`, `docs/` change | Lint and types, and the Python tests in eight parts, side by side |
| `ui.yml` | `ui/` changes | Types and unit tests, and the browser tests on the stand-in |
| `docs.yml` | `docs/`, `website/` change | Builds the site and checks its links. On `main` it also puts the site online |

They do nothing by themselves while the repository is private. Start one by hand in the Actions tab.

## License

By contributing you agree that your work is under the [Apache License 2.0](LICENSE), like the rest.
