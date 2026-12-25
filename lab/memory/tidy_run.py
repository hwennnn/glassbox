"""The run that asks for the draft. An agent like the others, only smaller: no tools, one step.

It goes through the same loop, so its call has a prompt that can be opened, a
price, and a journal: a worker killed after the answer does not ask twice.
"""

import sqlite3

from lab import runs
from lab.agents import Agent, Note
from lab.bot import home
from lab.bot.ctx import Ctx
from lab.memory import consolidate
from lab.runs import Run, Session

RULES = """You tidy notes. You have no tools. Answer with JSON only:
{"remove": [lines that are old or said twice, copied exactly],
 "add": [{"line": "- new line", "from": [the lines it joins, copied exactly]}]}"""


def start(ctx: Ctx, chat_id: str, home_dir: str) -> str:
    """Take the snapshot and save the run. Returns the run's id; if one is still at it, that one's."""
    busy = ctx.row(
        "SELECT r.id FROM tidy_up t JOIN run r ON json_extract(r.settings_json, '$.tidy') = t.id "
        "WHERE t.chat_id=? AND r.session_id=? AND r.state NOT IN ('done','failed','cancelled')",
        chat_id, ctx.session_id,
    )  # fmt: skip
    if busy:
        return busy["id"]
    with ctx.tx():
        tidy_id = consolidate.begin(ctx, chat_id, home_dir)
        settings = {"tidy": tidy_id}
        run = runs.create(ctx.db, ctx.session_id, "Tidy the notes.", agent="tidy", budget_limit=0.5, settings=settings)
    return run.id


def _notes(conn: sqlite3.Connection, session: Session, run: Run) -> list[Note]:
    """The snapshot, and not the file: what is checked later must be what the model saw."""
    ctx = Ctx(conn, session, run.id, run.step)
    snapshot = consolidate.snapshot(ctx, run.settings["tidy"])
    return [Note("MEMORY.md, a snapshot", home.memory_as_notes(snapshot), "what there is to tidy")]


def _use_the_draft(conn: sqlite3.Connection, session: Session, run: Run, reply: str) -> None:
    ctx = Ctx(conn, session, run.id, run.step)
    if run.parent_run_id:
        return  # a fork asks the question again; the notes belong to the first run
    consolidate.save_draft(ctx, run.settings["tidy"], reply)
    consolidate.apply(ctx, run.settings["tidy"])


TIDY = Agent(name="tidy", tools=[], rules=lambda conn, session, run: RULES, deliver=_notes, step_ended=_use_the_draft)
