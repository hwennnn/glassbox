"""Taking back half a job.

Some jobs are only worth something as a whole: order, pay, book the van. The world has no rollback for that, so
each thing that was done has an opposite: the payment is paid back, the order is cancelled. Newest first, because
a later thing may lean on an earlier one.

An opposite is an operation like any other, with its own line in the journal and its own key. So a worker that dies
in the middle leaves a list behind, and the next one goes on where it stopped.
"""

import sqlite3
from dataclasses import dataclass

from lab import journal
from lab.journal import Entry
from lab.runs import Run
from lab.tools import bank, own, records
from lab.tools.base import Args, Tool

# Only the engine calls these. The model does not see them in its tool list.
TOOLS = {tool.name: tool for tool in (bank.REFUND, *records.VANS, *records.TOOLS, *own.TOOLS)}


@dataclass(frozen=True)
class Opposite:
    of: Entry
    tool: Tool
    args: Args


def refused(entry: Entry) -> bool:
    """A clear no from a service. Nothing was done, and trying again will not help."""
    return entry.phase == "failed" and bool(entry.payload["result"]["data"].get("refused"))


def plan(conn: sqlite3.Connection, run: Run) -> tuple[list[Opposite], list[Entry]]:
    """What to take back, newest first, and what nobody can take back. Read from the journal each time."""
    back: list[Opposite] = []
    stays: list[Entry] = []
    for entry in reversed(journal.read(conn, run.id)):
        if entry.kind != "tool" or entry.phase not in ("result", "reconciled") or ":undo-" in entry.op_id:
            continue
        if not entry.payload["result"]["ok"]:
            continue
        args = entry.payload["args"]
        match entry.tool:
            case "bank_pay":
                back.append(Opposite(entry, TOOLS["bank_refund"], args))
            case "order_set":
                now = {**args, "status": "cancelled", "expect_version": args["expect_version"] + 1}
                back.append(Opposite(entry, TOOLS["order_set"], now))
            case "van_book":
                back.append(Opposite(entry, TOOLS["van_free"], args))
            case "file_append":  # books are not rubbed out: a second line says that the first no longer counts
                back.append(Opposite(entry, TOOLS["file_append"], {**args, "line": f"TAKEN BACK {args['line']}"}))
            case "mail_send" | "text_send":
                stays.append(entry)
    return back, stays


def op_id(run: Run, step: int, opposite: Opposite) -> str:
    """Named after the operation it takes back, so it can exist only once."""
    return f"{run.id}:{step}:undo-{opposite.of.op_id.split(':', 1)[1].replace(':', '-')}"
