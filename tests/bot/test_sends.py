"""A reply and a real SIGKILL at three places. The chat app outside has a database of its own; we ask that one."""

import os
import signal
import sqlite3
import subprocess
import sys

import pytest

from lab import paths
from lab.bot import sends

CHILD = """
import os, signal, sqlite3, sys
from lab import db, runs
from lab.bot import sends
from lab.bot.ctx import Ctx
session_id, chat_id, where, outside = sys.argv[1:]
ctx = Ctx(db.connect(), runs.get_session(db.connect(), session_id))
die = lambda: os.kill(os.getpid(), signal.SIGKILL)
if where == "before_the_row": die()
def deliver(send_id, text):
    if where == "before_the_send": die()
    app = sqlite3.connect(outside)
    app.execute("INSERT INTO said VALUES (?)", (text,)); app.commit()
    if where == "after_the_send": die()
    return "ok"
print(sends.send(ctx, "send1", chat_id, "owner", "Two invoices are paid.", deliver))
"""


@pytest.mark.parametrize(
    ("where", "state", "arrived"),
    [
        ("before_the_row", None, 0),
        ("before_the_send", "unknown", 0),
        ("after_the_send", "unknown", 1),
        ("never", "accepted", 1),
    ],
)
def test_a_kill_leaves_the_truth_or_an_honest_unknown(ctx, chat, data, where, state, arrived):
    outside = data / "chat_app.db"
    app = sqlite3.connect(outside)
    app.execute("CREATE TABLE said (text)")
    app.commit()
    child = subprocess.run(
        [sys.executable, "-c", CHILD, ctx.session_id, chat[0], where, str(outside)],
        cwd=paths.ROOT, env=os.environ | {"PYTHONPATH": str(paths.ROOT)}, timeout=30, capture_output=True, text=True,
    )  # fmt: skip
    assert child.returncode == (0 if where == "never" else -signal.SIGKILL), child.stderr
    sends.recover(ctx, chat[0])
    row = ctx.row("SELECT state FROM send")
    assert (row and row["state"]) == state
    assert app.execute("SELECT COUNT(*) FROM said").fetchone()[0] == arrived
    # Trying again with the same id sends nothing when the outcome is unknown.
    if state:
        sends.send(ctx, "send1", chat[0], "owner", "Two invoices are paid.", lambda *_: pytest.fail("sent again"))


def test_no_answer_is_unknown_and_no_is_rejected(ctx, chat):
    def lost(*_):
        raise TimeoutError("5 s")

    def no(*_):
        raise sends.Rejected("you are blocked")

    assert sends.send(ctx, "a", chat[0], "owner", "hi", lost) == "unknown"
    assert sends.send(ctx, "b", chat[0], "owner", "hi", no) == "rejected"


def test_no_reply_is_silence_only_when_it_stands_alone(ctx, chat):
    assert sends.send(ctx, "a", chat[0], "owner", " NO_REPLY\n", lambda *_: pytest.fail("sent")) == "silent"
    assert sends.send(ctx, "b", chat[0], "owner", "NO_REPLY means nothing to do", lambda *_: "ok") == "accepted"
