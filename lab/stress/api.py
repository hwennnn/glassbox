"""/api/stress: the matrix, run it, stop it."""

from typing import Any

from lab.stress import job, rows, view
from lab.web import HttpError, Request, Router

router = Router()
MOST = 10  # times each, in one press


@router.get("/api/stress")
def show(r: Request) -> Any:
    seen = view.matrix(r.conn)
    return {**seen, "sentence": view.sentence(seen["totals"])}


@router.post("/api/stress/run")
def run(r: Request) -> Any:
    """`faults`: only these rows; without it, all. `times`: how often each, every time with a new seed."""
    times = int(r.body.get("times", 1))
    if not 1 <= times <= MOST:
        raise ValueError(f"times must be 1 to {MOST}")
    faults = r.body.get("faults") or [row.id for row in rows.every()]
    try:
        began = job.begin(r.conn, faults, times)
    except job.Busy as error:
        raise HttpError(409, str(error)) from None
    return {"batch": began.batch, "total": began.total}


@router.post("/api/stress/stop")
def stop(r: Request) -> Any:
    now = job.current()
    if now is None or now.over:
        raise HttpError(409, "nothing is running")
    now.stop()
    return {"ok": True}
