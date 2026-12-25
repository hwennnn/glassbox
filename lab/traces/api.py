"""The routes of the traces. The server includes this router (lab/server.py)."""

from typing import Any

from lab.traces import blocks, explore, sql, trace
from lab.web import Request, Router

router = Router()


@router.get("/api/runs/:id/trace")
def show_trace(r: Request) -> Any:
    return trace.of_run(r.conn, r.params["id"])


@router.get("/api/runs/:id/blocks")
def show_blocks(r: Request) -> Any:
    return blocks.of_run(r.conn, r.params["id"])


@router.get("/api/explore")
def show_explore(r: Request) -> Any:
    return explore.explore(r.conn, r.query)


@router.get("/api/sql/schema")
def show_schema(r: Request) -> Any:
    return sql.schema()


@router.post("/api/sql")
def ask_sql(r: Request) -> Any:
    return sql.ask(r.conn, str(r.body.get("sql", "")))
