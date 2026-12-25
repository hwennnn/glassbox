"""The routes of the traces. The server includes this router (lab/server.py)."""

from typing import Any

from lab.traces import explore, trace
from lab.web import Request, Router

router = Router()


@router.get("/api/runs/:id/trace")
def show_trace(r: Request) -> Any:
    return trace.of_run(r.conn, r.params["id"])


@router.get("/api/explore")
def show_explore(r: Request) -> Any:
    return explore.explore(r.conn, r.query)
