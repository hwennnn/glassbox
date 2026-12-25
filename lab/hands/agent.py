"""The lead and its helpers. The same loop three times, with other tools: who may write is decided by the tool list."""

import json
import sqlite3
from dataclasses import replace
from typing import Any

from lab.agents import Agent, add
from lab.bot.ctx import Ctx
from lab.hands import team
from lab.runs import Run, Session
from lab.tools import own, records
from lab.tools.base import Args, Context, Result, Tool, params

LEAD = """\
You lead a small reading room at Harbour Street Books. You answer for the result.
If you have helpers, give each four documents. They start with an empty head: they know only your brief.
When two lines disagree, or a line was refused or is missing, open the source yourself.
Write the result on the list only when every document is accounted for. Then use finish."""

BELIEVES = """\
You lead a small reading room at Harbour Street Books.
If you have helpers, give each four documents. Take what they send, and write the result on the list.
Then use finish."""

THEY_WRITE = """\
You lead a small reading room at Harbour Street Books.
If you have helpers, give each four documents. Your helpers write on the list themselves.
When they have ended, use finish."""

READER = """\
You read documents for somebody else, who will not read them again.
Read all that you were given. Then send one digest, with the exact words each line rests on."""


def _lead_rules(conn: sqlite3.Connection, session: Session, run: Run) -> str:
    if session.settings.get("helpers_write"):
        return THEY_WRITE
    return LEAD if session.settings.get("check_digests", True) else BELIEVES


def _reader_rules(conn: sqlite3.Connection, session: Session, run: Run) -> str:
    return READER


def helpers_start(ctx: Context, args: Args) -> Result:
    """The helpers are saved in the transaction that journals this result: after a crash there are not twelve."""
    at = _at(ctx)
    if at.row("SELECT 1 FROM task WHERE owner_addr=?", ctx.run.id):
        raise ValueError("you have started your helpers already. Read what is missing yourself")
    team.start(at, ctx.run.id, args["slices"])
    many = len(args["slices"])
    return Result(
        f"STARTED {many} helpers. You sleep until all of them have ended.",
        _until_they_end(f"{many} helpers are reading"),
        then="park",
    )


def _until_they_end(reason: str) -> dict[str, Any]:
    return {"wait": {"mail_from": "helpers", "hours": None, "reason": reason}}


def _at(ctx: Context) -> Ctx:
    return Ctx(ctx.conn, ctx.session, ctx.run.id, ctx.step)


def helpers_wait(ctx: Context, args: Args) -> Result:
    """You may ask the lead something while its helpers read. That wakes it early, so it needs a way back to sleep."""
    if not team.waiting(_at(ctx), ctx.run.id):
        raise ValueError("nobody reads for you now")
    _at(ctx).emit("lead.said", "lead", args["say"])
    return Result(
        "SAID it. You sleep until your helpers have ended.", _until_they_end("the helpers are reading"), then="park"
    )


def finish(ctx: Context, args: Args) -> Result:
    """Being awake is no sign that the helpers have ended. Their note is."""
    if team.waiting(_at(ctx), ctx.run.id):
        raise ValueError("your helpers still read. Use helpers_wait")
    return own.finish(ctx, args)


def digest(ctx: Context, args: Args) -> Result:
    ctx.conn.execute(
        "INSERT OR REPLACE INTO digest (run_id, session_id, lines_json) VALUES (?,?,?)",
        (ctx.run.id, ctx.session.id, json.dumps(args["lines"])),
    )
    return Result(f"SENT a digest of {len(args['lines'])} lines.", then="finish")


def _count_at_the_end(conn: sqlite3.Connection, session: Session, run: Run, reply: str) -> None:
    ctx = Ctx(conn, session, run.id, run.step)
    if ctx.row("SELECT 1 FROM journal WHERE run_id=? AND step=? AND tool='finish'", run.id, run.step):
        ctx.emit("heads.counted", "lab", team.count(ctx, run.id))


START = Tool(
    "helpers_start",
    "Start one helper per slice. You sleep until all have ended.",
    params(slices={"type": "array", "items": {"type": "string"}, "description": "The documents for each helper"}),
    "local",
    helpers_start,
)
WAIT = Tool(
    "helpers_wait",
    "Say something to the owner, and sleep until your helpers have ended.",
    params(say="What the owner should know now"),
    "local",
    helpers_wait,
)
DIGEST = Tool(
    "digest",
    "Send what you found and end your work.",
    params(lines={"type": "array", "items": {"type": "string"}, "description": "contract | day | document | words"}),
    "local",
    digest,
)

_ALL = {tool.name: tool for tool in [*records.TOOLS, *own.TOOLS]}
READ, WRITE = [_ALL["doc_read"]], [_ALL["order_get"], _ALL["order_set"]]
TEAM = tuple(
    add(agent)
    for agent in (
        Agent(
            "lead",
            [START, WAIT, *READ, *WRITE, replace(_ALL["finish"], perform=finish)],
            _lead_rules,
            step_ended=_count_at_the_end,
        ),
        # The same job in one head.
        Agent("lead_alone", [*READ, *WRITE, _ALL["finish"]], _lead_rules, step_ended=_count_at_the_end),
        # A helper cannot write: the tool is not in its list, so no sentence in a contract can talk it into it.
        Agent("reader", [*READ, DIGEST], _reader_rules),
        Agent("reader_writer", [*READ, *WRITE, DIGEST], _reader_rules),
    )
)
