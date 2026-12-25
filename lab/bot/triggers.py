"""What wakes the bot when nobody writes to it.

timer      every so often, or at one time each day
event      something happened outside; the same event wakes once
once       a wait: the first matching event, or a deadline, whichever comes first
heartbeat  look at a few facts in code; wake the model only when one is wrong

`next_at` is in the row. There is no timer in memory that a crash could lose.
"""

import json
import sqlite3
from collections.abc import Callable
from typing import Any

from lab import clock, runs
from lab.bot import chat, items, mailbox, workers
from lab.bot.ctx import Ctx, Refused
from lab.hands import team
from lab.memory import tidy_run
from lab.shift import foreman
from lab.tools import client

MAX_PENDING = 20  # a bot that books a new check at every wake must hit a wall
MIN_EVERY = 60.0


def create(
    ctx: Ctx,
    agent: str,
    kind: str,
    title: str,
    spec: dict[str, Any],
    item_id: str | None = None,
    key: str | None = None,
) -> str:
    """Book a wake-up. `key` names its purpose: booking it again moves it, and does not add one."""
    if kind in ("timer", "heartbeat") and spec.get("every", MIN_EVERY) < MIN_EVERY:
        raise Refused(f"a timer may not run more often than every {MIN_EVERY:.0f} s")
    if kind == "once" and "by" not in spec:
        # An event may never come. Without a deadline the wait would be forever, and silent.
        raise Refused("a wait needs a deadline")
    trigger_id = f"trg_{ctx.session_id}_{key}" if key else ctx.new_id("trg")
    next_at = (
        spec.get("by") if kind == "once" else spec.get("at", ctx.now() + spec["every"] if "every" in spec else None)
    )
    with ctx.tx():
        waiting = ctx.rows(
            "SELECT id FROM \"trigger\" WHERE session_id=? AND agent=? AND state='on'", ctx.session_id, agent
        )
        if len(waiting) >= MAX_PENDING and trigger_id not in [row["id"] for row in waiting]:
            raise Refused(f"{agent} already has {MAX_PENDING} wake-ups booked")
        ctx.db.execute(
            'INSERT INTO "trigger" (id, session_id, agent, kind, title, spec_json, item_id, next_at) '
            "VALUES (?,?,?,?,?,?,?,?) "
            "ON CONFLICT (id) DO UPDATE SET title=excluded.title, spec_json=excluded.spec_json, "
            "next_at=excluded.next_at, state='on'",
            (trigger_id, ctx.session_id, agent, kind, title, json.dumps(spec), item_id, next_at),
        )
        ctx.emit("trigger.set", agent, f"{kind}: {title}", spec)
    return trigger_id


def next_wake(ctx: Ctx) -> float | None:
    row = ctx.row("SELECT MIN(next_at) AS at FROM \"trigger\" WHERE session_id=? AND state='on'", ctx.session_id)
    return row["at"] if row else None


def fire_due(ctx: Ctx, look: Callable[[], list[str]] = list) -> list[str]:
    """Fire everything whose time has come. `look` is the heartbeat's check; it returns what is wrong."""
    woke = []
    due = ctx.rows(
        "SELECT * FROM \"trigger\" WHERE session_id=? AND state='on' AND next_at<=? ORDER BY next_at",
        ctx.session_id,
        ctx.now(),
    )
    for row in due:
        spec = json.loads(row["spec_json"])
        with ctx.tx():
            if row["kind"] == "heartbeat":
                wrong = look()
                if wrong:
                    _wake(ctx, row, "Heartbeat found: " + "; ".join(wrong), "; ".join(wrong))
                    woke.append(row["id"])
                else:
                    # The usual case. No model call, no cost, and a row that shows it did look.
                    _log(ctx, row["id"], None, "quiet", "looked, nothing to do, no model call")
            elif spec.get("do") == "tidy":
                # The nightly tidy-up. It does not wake the chat: a small run of its own drafts, and code checks.
                for one in ctx.rows("SELECT * FROM chat WHERE session_id=? AND agent=?", ctx.session_id, row["agent"]):
                    run_id = tidy_run.start(ctx, one["id"], one["home"])
                    _log(ctx, row["id"], None, "quiet", f"the tidy-up is run {run_id}")
            elif row["kind"] == "once":
                _wake(ctx, row, f"The wait '{row['title']}' reached its deadline and nothing came.", "deadline")
                woke.append(row["id"])
            else:
                _wake(ctx, row, f"Timer: {row['title']}", "time")
                woke.append(row["id"])
            _book_next(ctx, row, spec)
    return woke


def _book_next(ctx: Ctx, row: dict[str, Any], spec: dict[str, Any]) -> None:
    every = spec.get("every")
    if every is None:
        ctx.db.execute("UPDATE \"trigger\" SET state='spent', next_at=NULL WHERE id=?", (row["id"],))
        return
    # After two days asleep there is one wake-up, not ninety-six: missed ticks are skipped.
    missed = int((ctx.now() - row["next_at"]) // every) + 1
    ctx.db.execute('UPDATE "trigger" SET next_at=? WHERE id=?', (row["next_at"] + missed * every, row["id"]))


def on_event(ctx: Ctx, event_key: str, event: dict[str, Any]) -> list[str]:
    """Something happened outside. Wake whoever waits for it, once per event."""
    woke = []
    waiting = ctx.rows(
        "SELECT * FROM \"trigger\" WHERE session_id=? AND kind IN ('event','once') AND state!='off'", ctx.session_id
    )
    for row in waiting:
        match = json.loads(row["spec_json"]).get("match", {})
        with ctx.tx():
            seen = ctx.row(
                "SELECT 1 FROM trigger_firing WHERE trigger_id=? AND event_key=? AND outcome='woke'",
                row["id"],
                event_key,
            )
            if seen:
                _log(ctx, row["id"], event_key, "duplicate", f"{event_key} was seen before")
            elif row["state"] == "spent":
                continue
            elif any(str(want).lower() not in str(event.get(name, "")).lower() for name, want in match.items()):
                _log(ctx, row["id"], event_key, "no_match", f"{event_key} is not what it waits for")
            else:
                _wake(ctx, row, f"{row['title']}: {event.get('text', event_key)}", event_key, event_key, "untrusted")
                woke.append(row["id"])
                if row["kind"] == "once":
                    ctx.db.execute("UPDATE \"trigger\" SET state='spent', next_at=NULL WHERE id=?", (row["id"],))
    return woke


def _wake(
    ctx: Ctx, row: dict[str, Any], text: str, note: str, event_key: str | None = None, trust: str = "tool"
) -> None:
    firing = _log(ctx, row["id"], event_key, "woke", note)
    mailbox.post(ctx, f"wake_{row['id']}_{firing}", row["agent"], row["title"], "wake", text, trust)


def _log(ctx: Ctx, trigger_id: str, event_key: str | None, outcome: str, note: str) -> int:
    cursor = ctx.db.execute(
        "INSERT INTO trigger_firing (trigger_id, event_key, outcome, note, at) VALUES (?,?,?,?,?)",
        (trigger_id, event_key, outcome, note, ctx.now()),
    )
    ctx.emit("trigger." + outcome, "trigger", f"{trigger_id}: {note}")
    return int(cursor.lastrowid or 0)


# ---- the scheduler's tick -------------------------------------------------


def tick(conn: sqlite3.Connection) -> None:
    """Called often by the server. It holds nothing between calls; everything it needs is in the rows."""
    for row in conn.execute("SELECT DISTINCT session_id FROM chat").fetchall():
        tick_session(Ctx(conn, runs.get_session(conn, row["session_id"])))
    team.tick(conn)
    foreman.tick(conn)


def next_moments(conn: sqlite3.Connection) -> list[float]:
    """When something of ours will happen by itself: an FYI has waited long enough, or a wait ends.

    Repeating timers are left out. They never end, so a clock that jumps to them would run away.
    """
    moments: list[float] = []
    for row in conn.execute("SELECT DISTINCT session_id FROM chat").fetchall():
        ctx = Ctx(conn, runs.get_session(conn, row["session_id"]))
        own: list[float | None] = []
        for one in ctx.rows("SELECT agent, run_id FROM chat WHERE session_id=?", ctx.session_id):
            run = runs.get(conn, one["run_id"])
            if run.state == "parked" and run.pause_mode != "paused":
                own.append(mailbox.wakes_at(ctx, one["agent"]))
        if ctx.session.settings.get("auto_jump", True):
            own += [
                one["next_at"]
                for one in ctx.rows(
                    "SELECT next_at FROM \"trigger\" WHERE session_id=? AND state='on' AND kind='once'", ctx.session_id
                )
            ]
        # In the time of the lab, which is not the time of a session that began as a fork.
        moments += [moment + clock.behind(conn, ctx.session_id) for moment in own if moment is not None]
    return moments


def _outside_mail(ctx: Ctx) -> None:
    """Mail in the shop's inbox. It is posted with the trust of a stranger, whatever name it carries."""
    for mail in client.ask(ctx.db, ctx.session_id, "inbox", "list", {}) or []:
        mail_id = f"inbox_{ctx.session_id}_{mail['id']}"
        if ctx.row("SELECT 1 FROM mail WHERE id=?", mail_id):
            continue
        whole = client.ask(ctx.db, ctx.session_id, "inbox", "read", {"mail_id": mail["id"]})
        if whole is None:
            continue  # the inbox does not answer now; the next tick asks again
        text = f"{mail['subject']}. {whole['body']}"
        on_event(ctx, mail_id, {"from": mail["sender"], "text": text})
        for one in ctx.rows("SELECT agent FROM chat WHERE session_id=?", ctx.session_id):
            mailbox.post(ctx, mail_id, one["agent"], mail["sender"], "fyi", text, "untrusted")


def tick_session(ctx: Ctx) -> None:
    if ctx.session.settings.get("bot_reads_inbox"):
        _outside_mail(ctx)
    items.send_owed_mail(ctx)
    workers.settle_ended_runs(ctx)
    fire_due(ctx, look=lambda: heartbeat_look(ctx))
    chat.wake_for_mail(ctx)


def heartbeat_look(ctx: Ctx) -> list[str]:
    """The cheap checks. All of them are code; the model is woken only when one of them finds something."""
    wrong = [f"{item['id']} ({item['title']}): nothing is running for it" for item in items.idle_notes(ctx)]
    for row in ctx.rows(
        "SELECT id, at FROM send WHERE session_id=? AND state='unknown' AND at>?", ctx.session_id, ctx.now() - 3600
    ):
        wrong.append(f"nobody knows whether reply {row['id']} arrived")
    return wrong
