"""The bot's side of a fork: its home, what it was told, its memory and its mail, as they were before that step.

The engine copies the journal. These rows belong to the bot, so they are copied
here, when the chat of the fork is opened. Items, tasks and wake-ups are NOT
copied: they name workers of the first session, and a fork must not steer those.
"""

import json
from typing import Any

from lab import journal
from lab.agents import Note
from lab.bot import home, receipts
from lab.bot.ctx import Ctx
from lab.runs import Run


def bring_past(ctx: Ctx, run: Run, chat_id: str, folder: str, rules: str) -> None:
    old = ctx.row("SELECT * FROM chat WHERE run_id=?", run.parent_run_id)
    step = run.forked_at_step or 1
    start = ctx.row("SELECT MIN(at_sim) AS at FROM event WHERE run_id=? AND step=?", run.parent_run_id, step)
    if old is None or start is None or start["at"] is None:
        return
    until = start["at"]
    _home(ctx, old["id"], chat_id, folder, until)
    if step > 1:  # at step 1 the launch prompt is built again, and that writes the receipts
        ctx.db.execute(
            "UPDATE chat SET launch_ref=?, launch_json=? WHERE id=?", (old["launch_ref"], old["launch_json"], chat_id)
        )
        _receipts(ctx, old["id"], chat_id, run, rules)
    _memory(ctx, old["session_id"], until)
    _mail(ctx, run, old["session_id"], step)


def _home(ctx: Ctx, old: str, new: str, folder: str, until: float) -> None:
    for path in {row["path"] for row in ctx.rows("SELECT path FROM home_version WHERE chat_id=?", old)}:
        version = _version(ctx, old, path, until)
        if version:
            home.write(ctx, new, folder, path, ctx.get(version["text_ref"]), version["by"])


def _version(ctx: Ctx, chat_id: str, path: str, until: float, by: str = "%") -> dict[str, Any] | None:
    return ctx.row(
        "SELECT * FROM home_version WHERE chat_id=? AND path=? AND at<=? AND by LIKE ? ORDER BY id DESC LIMIT 1",
        chat_id, path, until, by,
    )  # fmt: skip


def _receipts(ctx: Ctx, old: str, new: str, run: Run, rules: str) -> None:
    """What the model held then: the version of each file at the last moment it was told about it."""
    receipts.told(ctx, new, "rules", rules, "launch", 1)
    for path in home.FILES:
        told = ctx.row(
            "SELECT MAX(at_sim) AS at FROM event WHERE run_id=? AND step<? AND (type='bot.launched' "
            "OR (type='bot.update_told' AND summary LIKE ?))",
            run.parent_run_id, run.forked_at_step, f"{path}%",
        )  # fmt: skip
        version = _version(ctx, old, path, told["at"]) if told and told["at"] is not None else None
        if version:
            receipts.told(ctx, new, path, ctx.get(version["text_ref"]), "update", 1)


def _memory(ctx: Ctx, old_session: str, until: float) -> None:
    rows = ctx.rows("SELECT * FROM memory WHERE session_id=? AND valid_from<=? ORDER BY rowid", old_session, until)
    new_id = {row["id"]: ctx.new_id("mem") for row in rows}
    for row in rows:
        if row["state"] == "superseded" and row["superseded_by"] not in new_id:
            row |= {"state": "active", "superseded_by": None}  # its successor comes later than this step
        row |= {
            "id": new_id[row["id"]],
            "session_id": ctx.session_id,
            "superseded_by": new_id.get(row["superseded_by"]),
            "derived_from": json.dumps([new_id[one] for one in json.loads(row["derived_from"]) if one in new_id]),
        }
        marks = ",".join("?" * len(row))
        ctx.db.execute(f"INSERT INTO memory ({', '.join(row)}) VALUES ({marks})", tuple(row.values()))


def _mail(ctx: Ctx, run: Run, old_session: str, step: int) -> None:
    """Mail of earlier steps is done with. The mail this step was woken for waits again, to be answered anew."""
    for handed in ctx.rows(
        "SELECT step, payload_ref FROM event WHERE run_id=? AND step<=? AND type='mail.handed' ORDER BY seq",
        run.parent_run_id, step,
    ):  # fmt: skip
        state = "queued" if handed["step"] == step else "acked"
        for mail_id in json.loads(ctx.get(handed["payload_ref"])):
            # Mail from the shop's inbox keeps its name there, or the fork would read it as new.
            inbox = f"inbox_{old_session}_"
            new_id = f"{ctx.session_id}/{mail_id}"
            if mail_id.startswith(inbox):
                new_id = f"inbox_{ctx.session_id}_{mail_id.removeprefix(inbox)}"
            ctx.db.execute(
                "INSERT INTO mail (id, session_id, to_addr, from_addr, type, body_ref, trust, state, origin_event, "
                "because, at) SELECT ?, ?, to_addr, from_addr, type, body_ref, trust, ?, origin_event, because, at "
                "FROM mail WHERE id=?",
                (new_id, ctx.session_id, state, mail_id),
            )


def told_at_first(ctx: Ctx, run: Run) -> list[Note] | None:
    """For lessons 17 and 19. A fork that begins at step 1 is given what its parent was given then. The shelf and the
    plan have moved on since, and a fork must not know its own future. None: this run is no fork."""
    if run.parent_run_id is None:
        return None
    first = [e for e in journal.read(ctx.db, run.parent_run_id) if e.kind == "deliver" and e.step == 1]
    return [Note(**note) for note in first[0].payload["home"]] if first else None
