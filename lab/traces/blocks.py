"""GET /api/runs/:id/blocks: what each part of the context was there for, and what it cost over the whole run.

A block is paid for again in every call that carries it. So a small block that comes in early can cost more than a
large one that comes in late, and only the sum over the run shows it.
"""

import json
import sqlite3
from typing import Any

from lab import config, runs
from lab.context import cache

Row = dict[str, Any]


def of_run(conn: sqlite3.Connection, run_id: str) -> Row:
    run = runs.get(conn, run_id)
    usual = cache.prices(config.load(conn, runs.get_session(conn, run.session_id), run))
    calls: dict[str, Row] = {}
    blocks: dict[tuple[str, str, int | None], Row] = {}
    rows = conn.execute(
        "SELECT manifest.*, model_call.prices_json, model_call.reply_ref IS NOT NULL AS answered FROM manifest"
        " JOIN model_call USING (call_id) WHERE manifest.run_id = ? ORDER BY model_call.rowid, block_no",
        (run_id,),
    )
    for row in rows:
        price = json.loads(row["prices_json"]) if row["prices_json"] else usual  # a file from before it was kept
        cost = row["tokens"] * price[row["cache"]] / 1_000_000
        call = calls.setdefault(
            row["call_id"],
            {"call_id": row["call_id"], "step": row["step"], "answered": bool(row["answered"]), "tokens": 0,
             "cost": 0.0, "layers": {}},
        )  # fmt: skip
        call["tokens"] += row["tokens"]
        call["cost"] += cost
        call["layers"][row["layer"]] = call["layers"].get(row["layer"], 0) + row["tokens"]
        # The same words from the same event are the same block, wherever they stand in the prompt.
        block = blocks.setdefault(
            (row["layer"], row["title"], row["origin_event"]),
            {"layer": row["layer"], "title": row["title"], "origin_event": row["origin_event"],
             "reason": row["reason"], "ranges": [], "in": set(), "texts": set(), "total_tokens": 0, "read_tokens": 0,
             "cost": 0.0, "cost_without_cache": 0.0, "left_because": None},
        )  # fmt: skip
        block["in"].add(row["call_id"])
        block["texts"].add(row["sha"])
        block["tokens"], block["text_ref"] = row["tokens"], row["sha"]  # as it was last
        block["total_tokens"] += row["tokens"]
        block["read_tokens"] += row["tokens"] if row["cache"] == "read" else 0
        block["cost"] += cost
        block["cost_without_cache"] += row["tokens"] * price["none"] / 1_000_000
    order = list(calls)
    for block in blocks.values():
        block["ranges"] = _ranges([call_id in block["in"] for call_id in order], [calls[c]["step"] for c in order])
        block["from_step"], block["to_step"] = block["ranges"][0][0], block["ranges"][-1][1]
        block["calls"], block["versions"] = len(block.pop("in")), len(block.pop("texts"))
        block["still_there"] = block["to_step"] == calls[order[-1]]["step"]
        if not block["still_there"]:
            block["left_because"] = _left(conn, run_id, block)
        block["cost"] = round(block["cost"], 6)
        block["cost_without_cache"] = round(block["cost_without_cache"], 6)
    for call in calls.values():
        call["cost"] = round(call["cost"], 6)
    return {
        "run_id": run_id,
        "blocks": sorted(blocks.values(), key=lambda b: -b["cost"]),
        "calls": list(calls.values()),
        "total": {
            "tokens": sum(c["tokens"] for c in calls.values()),
            "cost": round(sum(b["cost"] for b in blocks.values()), 6),
            "cost_without_cache": round(sum(b["cost_without_cache"] for b in blocks.values()), 6),
        },
        "note": "Tokens are our own estimate. This is the price of what was sent; the answers and the calls for a"
        " summary come on top.",
    }


def _ranges(present: list[bool], steps: list[int]) -> list[list[int]]:
    """From which step to which. A block can go and come back: evidence is there only when it fits the question."""
    out: list[list[int]] = []
    before = False
    for here, step in zip(present, steps, strict=True):
        if here and before:
            out[-1][1] = step
        elif here:
            out.append([step, step])
        before = here
    return out


def _left(conn: sqlite3.Connection, run_id: str, block: Row) -> str | None:
    """The reason the prompt builder wrote down when it left the block out. None: it wrote none."""
    row = conn.execute(
        "SELECT dropped.reason FROM dropped JOIN model_call USING (call_id) WHERE run_id = ? AND step > ?"
        " AND layer = ? AND title = ? ORDER BY model_call.rowid LIMIT 1",
        (run_id, block["to_step"], block["layer"], block["title"]),
    ).fetchone()
    return row["reason"] if row else None
