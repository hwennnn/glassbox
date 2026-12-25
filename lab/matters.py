"""Which blocks of a prompt did the next step rest on? Take each kind out in turn, and ask the model again.

This is "Run again without this" for one step at a time, and for every step of a run. Only the simulated model is asked,
because it is free and always answers the same. With a real model one answer would prove nothing: ask it many times.
"""

import json
import sqlite3
from typing import Any

from lab import blobs
from lab.model import sim


def of_run(conn: sqlite3.Connection, run_id: str) -> dict[str, list[dict[str, Any]]]:
    """For each kind of block that was ever sent: the steps where the model does something else without it."""
    found: dict[str, list[dict[str, Any]]] = {}
    calls = conn.execute(
        "SELECT * FROM model_call WHERE run_id = ? AND purpose = 'step' ORDER BY rowid",
        (run_id,),
    ).fetchall()
    for call in calls:
        request = json.loads(blobs.get_text(conn, call["request_ref"]))
        said = _asks_for(request)
        rows = conn.execute(
            "SELECT block_no, layer FROM manifest WHERE call_id = ? ORDER BY block_no", (call["call_id"],)
        )
        places: dict[str, set[int]] = {}
        for row in rows:
            places.setdefault(row["layer"], set()).add(row["block_no"])
        for layer, blocks in places.items():
            without = _asks_for(_take_out(request, layer, blocks))
            changes = found.setdefault(layer, [])
            if without != said:
                changes.append({"step": call["step"], "with": said, "without": without})
    return found


def _take_out(request: dict[str, Any], layer: str, blocks: set[int]) -> dict[str, Any]:
    if layer == "tools":
        return {**request, "tools": []}
    # Block 1 is the tool list, so the first message is block 2.
    return {**request, "messages": [m for number, m in enumerate(request["messages"], 2) if number not in blocks]}


def _asks_for(request: dict[str, Any]) -> list[str]:
    """What it wants done. Its words do not count: they can sound the same while nothing happens."""
    message = json.loads(sim.complete(json.dumps(request)))["choices"][0]["message"]
    return [f"{c['function']['name']} {c['function']['arguments']}" for c in message.get("tool_calls", [])]
