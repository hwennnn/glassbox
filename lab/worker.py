"""A worker process: `python -m lab.worker <run> <worker id> [line]`. It claims one run, drives it, and exits.

It is a process of its own so that it can be killed at any line. Nothing it knows is lost with it, because
everything it knows is in lab.db.
"""

import sys
import traceback

from lab import db, events, runs, turns
from lab.loop import drive
from lab.orphan import exit_with_parent


def main() -> None:
    run_id, worker_id, *line = sys.argv[1:]
    exit_with_parent()
    if line:
        turns.join(line[0])
        turns.wait()
    events.written_by(worker_id)
    conn = db.reopen()
    try:
        drive(conn, run_id, worker_id)
    except Exception:
        # A bug, not a planned fault. Put it in the trace, then die: the lease and the journal do the rest.
        run = runs.get(conn, run_id)
        trace = traceback.format_exc()
        words = f"{worker_id} crashed: {trace.strip().splitlines()[-1]}"
        events.emit(
            conn, run.session_id, "worker.crashed", words, run_id=run_id, step=run.step, actor=worker_id,
            status="fail", payload={"traceback": trace},
        )  # fmt: skip
        raise SystemExit(1) from None


if __name__ == "__main__":
    main()
