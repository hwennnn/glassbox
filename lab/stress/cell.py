"""One run of one cell, in a process and a lab of its own: `python -m lab.stress.cell <fault> <on|off> <seed>`.

GLASSBOX_DATA names an empty folder. The services, the workers, the clock and the kills are the real ones. What came
out goes to `result.json` in that folder; `job.py` copies the trace out of it and throws the folder away.
"""

import json
import os
import signal
import sys
import threading
import time
from pathlib import Path
from typing import Any

from lab import paths, runs
from lab.lessons.base import start
from lab.lessons.play import Play
from lab.policy import approvals
from lab.stress import judge, rows
from lab.supervisor import Supervisor

LIMIT = 150.0  # real seconds for one run on a very busy computer
PREFIXES = ("r", "s", "m", "c", "E", "A", "f", "v", "w-", "w", "in", "mail")


class NotFired(Exception):
    """The fault never happened, so this run proves nothing."""


def main(argv: list[str]) -> int:
    fault, side, seed, first_id, first_event = argv[0], argv[1], int(argv[2]), int(argv[3]), int(argv[4])
    _leave_with_parent()
    signal.signal(signal.SIGTERM, _stop)
    approvals.answers_here = "test"  # the trace must not say that the reader answered
    began = time.monotonic()
    supervisor = Supervisor(take_turns=True)
    try:
        _number_from(supervisor.conn, first_id, first_event)
        supervisor.start_services()
        try:
            result = run(supervisor, rows.find(fault), side, seed)
        except (TimeoutError, NotFired) as error:
            result = {"ok": None, "words": f"No result: {error}", "session_id": None}
        result["seconds"] = round(time.monotonic() - began, 2)
        (paths.data_dir() / "result.json").write_text(json.dumps(result))
    finally:
        supervisor.stop()
    return 0


def run(supervisor: Supervisor, row: rows.Row, side: str, seed: int) -> dict[str, Any]:
    lesson = rows.lesson_of(row, side, seed)
    conn = supervisor.conn
    session_id, run_ids = start(conn, lesson, variant=lesson.variants[0])
    play = Play(supervisor, lesson, session_id, run_ids)
    person = lesson.person or (lambda p: p.decide_all())

    def watch() -> bool:
        if row.during:
            row.during(play)
        return False

    for _ in range(40):
        play.until_rest(LIMIT, watch)
        if not person(play):
            break
    if row.faults and conn.execute(
        "SELECT 1 FROM event WHERE session_id = ? AND (type LIKE 'fault.%' AND type != 'fault.armed') LIMIT 1",
        (session_id,),
    ).fetchone() is None:  # fmt: skip
        raise NotFired("the fault did not happen")
    if row.during and "killed" not in play.done:
        raise NotFired("the services were not killed")
    return _tell(play, row, session_id, run_ids)


def _tell(play: Play, row: rows.Row, session_id: str, run_ids: list[str]) -> dict[str, Any]:
    conn = play.conn
    ended = [runs.get(conn, r) for r in run_ids]
    session = runs.get_session(conn, session_id)
    questions = [q for r in run_ids for q in approvals.for_run(conn, r)]
    # A yes to an amount is a rule at work. A question about what happened, or for help, is somebody being told.
    told = [q for q in questions if q["kind"] != "action"] or [q for q in questions if q["state"] == "denied"]
    spent = conn.execute("SELECT coalesce(sum(cost), 0) AS n FROM model_call").fetchone()["n"]
    steps = max(r.step for r in ended) - 1
    seen = judge.Seen(
        [r.state for r in ended], steps, len(told), _failed(conn), _refused(conn), spent, session.budget_limit
    )
    verdict = judge.look(play.world(), row.wanted, seen)
    run_id, step = _where(conn, session_id, verdict, run_ids)
    return {
        "ok": verdict.ok,
        "words": verdict.words,
        "steps": steps,
        "asked": len(told),
        "session_id": session_id,
        "run_id": run_id,
        "step": step,
        "facts": {"states": [r.state for r in ended], "workers": _count(conn, "worker"), "spent": round(spent, 4)},
    }


def _where(conn: Any, session_id: str, verdict: judge.Verdict, run_ids: list[str]) -> tuple[str, int]:
    """The step to open: where the harm was done, or where the run was saved."""
    for op in verdict.bad_ops:
        if op and op.count(":") >= 1 and op.split(":")[1].isdigit():
            return op.split(":")[0], int(op.split(":")[1])
    # The way out of trouble, then the trouble itself. The newest line of the first kind that is there.
    for kinds in (
        "type = 'phase.result' AND (summary LIKE 'Settled%' OR summary LIKE '%DENIED%' OR summary LIKE '%WAITING%')",
        "type = 'phase.check' AND status = 'fail'",
        "type IN ('volume.wake', 'lease.refused', 'budget.refused')",
        "type LIKE 'fault.%' AND type != 'fault.armed'",
        "status = 'fail' AND actor != 'supervisor'",
    ):
        row = conn.execute(
            f"SELECT run_id, step FROM event WHERE session_id = ? AND run_id IS NOT NULL AND step IS NOT NULL"
            f" AND ({kinds}) ORDER BY seq LIMIT 1",
            (session_id,),
        ).fetchone()
        if row:
            return row["run_id"], row["step"]
    last = runs.get(conn, run_ids[0])
    return last.id, max(1, last.step - 1)


def _failed(conn: Any) -> list[judge.Failed]:
    found = conn.execute(
        "SELECT run_id, step, summary FROM event WHERE type = 'phase.check' AND status = 'fail' ORDER BY seq"
    )
    return [judge.Failed(row["run_id"], row["step"], row["summary"]) for row in found]


def _refused(conn: Any) -> int:
    return conn.execute("SELECT count(*) AS n FROM event WHERE type = 'fault.error_500'").fetchone()["n"]


def _count(conn: Any, table: str) -> int:
    return conn.execute(f"SELECT count(*) AS n FROM {table}").fetchone()["n"]


def _number_from(conn: Any, first_id: int, first_event: int) -> None:
    """Ids and event numbers that the big lab has not given out, so that the trace can be copied there as it is."""
    conn.executemany("INSERT OR REPLACE INTO counter(name, n) VALUES (?, ?)", [(p, first_id) for p in PREFIXES])
    conn.execute("DELETE FROM sqlite_sequence WHERE name = 'event'")
    conn.execute("INSERT INTO sqlite_sequence(name, seq) VALUES ('event', ?)", (first_event,))


def _stop(signum: int, frame: Any) -> None:
    raise SystemExit(3)  # the finally above ends the workers and the services


def _leave_with_parent() -> None:
    """Like lab/orphan.py, but politely: this process has children, and one of them may be frozen."""
    parent = os.getppid()

    def watch() -> None:
        while os.getppid() == parent:
            time.sleep(0.5)
        os.kill(os.getpid(), signal.SIGTERM)

    threading.Thread(target=watch, daemon=True).start()


if __name__ == "__main__":
    Path(os.environ["GLASSBOX_DATA"]).mkdir(parents=True, exist_ok=True)  # KeyError: never in the real data by accident
    sys.exit(main(sys.argv[1:]))
