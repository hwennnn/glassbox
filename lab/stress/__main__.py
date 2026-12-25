"""The matrix without a browser.

    uv run python -m lab.stress                          every fault, once
    uv run python -m lab.stress --times 5                five times each, every time with another seed
    uv run python -m lab.stress lost-bank circles        only these
    uv run python -m lab.stress --list                   their names

The results go to the data folder of the app, so the page shows them. It ends with 1 when a fault did harm with every
protection on and that hole is not a known one.
"""

import argparse
import contextlib
import signal
import sys
from typing import Any

from lab import db
from lab.services import store
from lab.stress import job, rows, view

SIGN = {True: "ok ", False: "BAD", None: " ? "}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m lab.stress", description="Every fault, with and without")
    parser.add_argument("faults", nargs="*")
    parser.add_argument("--times", type=int, default=1)
    parser.add_argument("--at-once", type=int, default=job.AT_ONCE)
    parser.add_argument("--list", action="store_true")
    asked = parser.parse_args(argv)
    if asked.list:
        for row in rows.every():
            print(f"{row.id:<22} {row.group}: {row.title}")
        return 0
    try:
        chosen = [rows.find(name).id for name in asked.faults] or [row.id for row in rows.every()]
    except KeyError as error:
        parser.error(str(error.args[0]))
    conn = db.connect()
    store.connect().close()
    work = job.Job(conn, chosen, max(1, asked.times), asked.at_once)
    signal.signal(signal.SIGTERM, lambda *_: work.stop())
    signal.signal(signal.SIGINT, lambda *_: work.stop())
    worse: list[dict[str, Any]] = []

    def tell(row: dict[str, Any]) -> None:
        side = "all on" if row["side"] == "on" else f"{rows.find(row['fault']).guard} off"
        with contextlib.suppress(BrokenPipeError):
            print(f"{SIGN[row['ok']]} {row['fault']:<22} {side:<22} {row['words']}", flush=True)
        if row["side"] == "on" and not row["ok"] and not rows.find(row["fault"]).known:
            worse.append(row)

    work.run(conn, tell)
    if work.stopping:
        print(f"Stopped after {work.done} of {work.total}")
        return 130
    seen = view.matrix(conn)
    print(f"\n{view.sentence(seen['totals'])}")
    for row in rows.every():
        if row.known and row.id in chosen:
            print(f"Known hole, {row.id}: {row.known}")
    for bad in worse:
        print(f"HARM WITH EVERY PROTECTION ON: {bad['fault']}, seed {bad['seed']}: {bad['words']}")
    return 1 if worse else 0


if __name__ == "__main__":
    sys.exit(main())
