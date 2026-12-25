"""Which program works on a run: the one it began with, or the one that is live today.

A deploy changes the code, and not the runs that sleep. Their journals were written by the program before. An
open call in such a journal names a tool, and the new program may not have that tool any more.

Two ways out. The number of the program is saved with the run, and the run keeps that program to its end. Or the
new program knows the old names, and says so: then a run may move over, and the one place where old and new meet
has a name of its own (`patched`, below).
"""

import sqlite3
from dataclasses import dataclass, field, replace

from lab import clock, events, runs
from lab.agents import Agent
from lab.db import tx
from lab.runs import FINAL, Run, Session
from lab.tools.base import Tool


@dataclass(frozen=True)
class Program:
    number: int
    words: str
    renamed: dict[str, str] = field(default_factory=dict)  # old name of a tool -> its name in this program
    more_rules: str = ""

    def build(self, agent: Agent) -> Agent:
        """The agent as this program knows it."""
        tools = [replace(tool, name=self.renamed.get(tool.name, tool.name)) for tool in agent.tools]
        return replace(
            agent, tools=tools, rules=lambda c, s, r: "\n".join(filter(None, (agent.rules(c, s, r), self.more_rules)))
        )


PROGRAMS = {
    1: Program(1, "as it always was"),
    2: Program(
        2,
        "text_send is called message_send now, and each payment needs a receipt",
        {"text_send": "message_send"},
        "After each payment, mail the owner a receipt.",
    ),
}


class DoesNotFit(Exception):
    """The journal speaks of something this program does not have. Guessing would be worse than stopping."""


def live(conn: sqlite3.Connection, session: Session) -> int:
    """The number of the program that is live now. A session without a planned release has only the first."""
    row = conn.execute("SELECT max(number) AS n FROM release WHERE session_id = ?", (session.id,)).fetchone()
    return row["n"] or 1


def choose(conn: sqlite3.Connection, session: Session, run: Run) -> Program:
    """Asked each time a worker takes the run. The first time, the number is saved."""
    now = live(conn, session)
    conn.execute("INSERT OR IGNORE INTO run_program(run_id, number) VALUES (?, ?)", (run.id, now))
    began = conn.execute("SELECT number FROM run_program WHERE run_id = ?", (run.id,)).fetchone()["number"]
    may_move = not session.on("program_version") or session.settings.get("patched", False)
    number = now if may_move else began
    if now != 1 and run.step:
        words = f"Program {number} takes the run. It began with program {began}, and program {now} is live"
        events.emit(conn, session.id, "program.chosen", words, run_id=run.id, step=run.step, status="info")
    return PROGRAMS[number]


def tool_for(session: Session, program: Program, tools: dict[str, Tool], name: str) -> Tool | None:
    """The tool behind a name in the journal."""
    if name in tools:
        return tools[name]
    if patched(session):
        return tools.get(program.renamed.get(name, ""))
    return None


def patched(session: Session) -> bool:
    """The patch point. Here a new program asks: may I meet journals of the old one? It stays in the code until the
    last old run has ended."""
    return bool(session.settings.get("patched", False))


# --- the release itself ---


def _planned(conn: sqlite3.Connection) -> list[tuple[str, float]]:
    """Releases that are still to come, in sessions where somebody has work left. Times are the session's own."""
    open_run = f"SELECT 1 FROM run WHERE session_id = session.id AND state NOT IN {FINAL} AND pause_mode != 'paused'"
    rows = conn.execute(
        "SELECT id, created_at + json_extract(settings_json, '$.release_after') AS at FROM session"
        " WHERE json_extract(settings_json, '$.release_after') IS NOT NULL"
        f" AND id NOT IN (SELECT session_id FROM release) AND EXISTS ({open_run})"
    )
    return [(row["id"], row["at"]) for row in rows]


def release_due(conn: sqlite3.Connection) -> None:
    """Put the new program live when its time has come, whoever is asleep."""
    for session_id, at in _planned(conn):
        if clock.now(conn, session_id) < at:
            continue
        with tx(conn):
            conn.execute("INSERT INTO release(session_id, number, at) VALUES (?, 2, ?)", (session_id, at))
            words = f"Program 2 is live: {PROGRAMS[2].words}"
            for run in runs.in_session(conn, session_id):  # each run that is under way, because each must choose
                if run.state not in FINAL:
                    events.emit(conn, session_id, "program.released", words, run_id=run.id, actor="you", status="info")


def next_moments(conn: sqlite3.Connection) -> list[float]:
    return [at + clock.behind(conn, session_id) for session_id, at in _planned(conn)]
