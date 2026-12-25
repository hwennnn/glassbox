"""Three roles. What each may do is its tool list: the planner cannot send, the checker cannot change anything."""

import json
import re
import sqlite3
from typing import Any

from lab.agents import Agent, Note, add
from lab.bot import fork
from lab.bot.ctx import Ctx
from lab.runs import Run, Session
from lab.shift import foreman
from lab.tools import own, post, records
from lab.tools.base import Args, Context, Result, Tool, params

PLANNER = """\
You plan a job for others at Harbour Street Books. You do none of it.
Write down first what done means, so that somebody who was not here can check it. Then one item for each piece."""

WORKER = """\
You work one shift on a longer job at Harbour Street Books. Others come after you, and they do not know what you know.
For each order: tell the supplier once, then set the order to "moved"."""

HAND_OVER = """\
Do only what is open in the plan. Mark each item when it is done. Begin nothing that you cannot end.
In your last step, write a note: what is done, what is blocked, and the exact next step."""

LOOSE_NOTE = "\nIn your last step, write a note for the next one."

CHECKER = """\
You check the work of somebody else at Harbour Street Books. You cannot change anything.
Take the contract. Look at every item yourself, and say what you found. Nobody's word counts as a look."""


def _at(ctx: Context) -> Ctx:
    return Ctx(ctx.conn, ctx.session, ctx.run.id, ctx.step)


def _change(ctx: Context, sql: str, *args: Any) -> None:
    """A fork tries another way in a world of its own. The plan belongs to the first run, so a fork leaves it alone."""
    if not ctx.run.parent_run_id:
        ctx.conn.execute(sql, args)


def plan_write(ctx: Context, args: Args) -> Result:
    if not args["contract"] or not args["items"]:
        raise ValueError("a plan needs a contract and at least one item")
    job, contract = ctx.run.settings["job"], _at(ctx).put(json.dumps(args["contract"]))
    _change(ctx, "UPDATE job SET contract_ref=? WHERE id=?", contract, job)
    for no, what in enumerate(args["items"], 1):
        _change(ctx, "INSERT INTO job_item (job_id, no, what, state) VALUES (?,?,?,'open')", job, no, what)
    _at(ctx).emit("job.planned", "planner", f"{len(args['items'])} items. Done means: {' '.join(args['contract'])}")
    return Result("SAVED the contract and the plan.", then="finish")


def item_done(ctx: Context, args: Args) -> Result:
    """Saved with the result of this call, in one transaction. So a session that dies here leaves a true plan."""
    row = _item(ctx, args["item"])
    done = "UPDATE job_item SET state='done', why='', by_run=? WHERE job_id=? AND no=?"
    _change(ctx, done, ctx.run.id, row["job_id"], row["no"])
    return Result(f"MARKED item {row['no']}, {args['item']}, as done.")


def note_write(ctx: Context, args: Args) -> Result:
    _change(
        ctx, "INSERT INTO job_note (job_id, run_id, text, at) VALUES (?,?,?,?)",
        ctx.run.settings["job"], ctx.run.id, args["note"], _at(ctx).now(),
    )  # fmt: skip
    _at(ctx).emit("job.note", "worker", args["note"].replace("\n", " "))
    return Result("SAVED the note. Your shift is over.", then="finish")


def verdict(ctx: Context, args: Args) -> Result:
    """One line for each item, or it does not count: silence about an item must not look like a yes."""
    found = dict(re.findall(r"^(?:PASS|FAIL) (ORD-\d+) \| (.+)$", "\n".join(args["lines"]), re.M))
    rows = foreman.items(_at(ctx), ctx.run.settings["job"])
    silent = [row["what"] for row in rows if not any(order in row["what"] for order in found)]
    if silent:
        raise ValueError(f"no line about: {'; '.join(silent)}")
    failed = [line for line in args["lines"] if line.startswith("FAIL")]
    for line in failed:
        order, why = line.removeprefix("FAIL ").split(" | ", 1)
        row = _item(ctx, order)
        _change(
            ctx, "UPDATE job_item SET state='open again', why=? WHERE job_id=? AND no=?", why, row["job_id"], row["no"]
        )  # fmt: skip
    words = f"{len(args['lines']) - len(failed)} of {len(args['lines'])} hold. {' '.join(failed)}".strip()
    _at(ctx).emit("job.checked", "checker", words, args["lines"], "fail" if failed else "ok")
    return Result(f"SAVED: {words}", then="finish")


def _item(ctx: Context, name: str) -> dict[str, Any]:
    for row in foreman.items(_at(ctx), ctx.run.settings["job"]):
        if name in row["what"]:
            return row
    raise ValueError(f"no item about {name} in the plan")


_LINES = {"type": "array", "items": {"type": "string"}}
PLAN = Tool(
    "plan_write",
    "Save what done means, and the items.",
    params(contract={**_LINES, "description": "What must be true"}, items={**_LINES, "description": "One per piece"}),
    "local",
    plan_write,
)
DONE = Tool("item_done", "Mark one item of the plan as done.", params(item="Its order"), "local", item_done)
NOTE = Tool("note_write", "Leave a note and end your shift.", params(note="The note"), "local", note_write)
VERDICT = Tool(
    "verdict", "Say what you found, one line for each item.",
    params(lines={**_LINES, "description": "PASS or FAIL, the order | what you saw"}), "local", verdict,
)  # fmt: skip


def _worker_rules(conn: sqlite3.Connection, session: Session, run: Run) -> str:
    mode = foreman.handover(Ctx(conn, session))
    return WORKER + {"full": f"\n{HAND_OVER}", "loose_note": LOOSE_NOTE}.get(mode, "")


def _handed_over(conn: sqlite3.Connection, session: Session, run: Run) -> list[Note]:
    ctx = Ctx(conn, session, run.id, run.step)
    before = fork.told_at_first(ctx, run)
    if before is not None:
        return before
    given = foreman.handed_over(ctx, run)
    return [Note(title, text, "handed over, from the record") for title, text in given.items()]


_ALL = {tool.name: tool for tool in [*records.TOOLS, *post.TOOLS, *own.TOOLS]}
_DO = [_ALL[name] for name in ("doc_read", "order_get", "mail_send", "order_set")]
CREW = (
    add(Agent("planner", [_ALL["doc_read"], PLAN], lambda conn, session, run: PLANNER)),
    add(Agent("worker", [*_DO, DONE, NOTE, _ALL["finish"]], _worker_rules, home=_handed_over)),
    add(Agent("checker", [_ALL["order_get"], VERDICT], lambda conn, session, run: CHECKER, home=_handed_over)),
)
