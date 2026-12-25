"""Items: the bot's durable list of work, kept outside the model's context.

A model can say "I'm on it" with nothing running at all. So whether something
moves an item forward is computed from facts: a live worker or a wait.
"""

import json
from typing import Any

from lab.bot import mailbox
from lab.bot.ctx import Ctx, Refused

OPEN = ("planned", "working", "waiting", "needs_you")
NOTE = "In progress, and nothing is running for it: no live worker, no wait."


class Stale(Refused):
    """Someone changed the item since the caller read it."""


def create(ctx: Ctx, title: str, done_means: str, actor: str, item_id: str | None = None) -> str:
    with ctx.tx():
        title = " ".join(title.split())  # it is shown in one line of a prompt, and must stay in it
        item_id = item_id or ctx.new_id("item")
        if get(ctx, item_id):
            return item_id
        ctx.db.execute(
            "INSERT INTO item (id, session_id, title, done_means, status) VALUES (?,?,?,?,'planned')",
            (item_id, ctx.session_id, title, done_means),
        )
        _event(ctx, item_id, "created", actor, {"title": title})
    return item_id


def get(ctx: Ctx, item_id: str) -> dict[str, Any] | None:
    row = ctx.row("SELECT * FROM item WHERE id=?", item_id)
    if row:
        row["question"] = json.loads(row.pop("question_json") or "null")
    return row


def all_items(ctx: Ctx) -> list[dict[str, Any]]:
    ids = ctx.rows("SELECT id FROM item WHERE session_id=? ORDER BY rowid", ctx.session_id)
    return [item for row in ids if (item := get(ctx, row["id"]))]


def _event(ctx: Ctx, item_id: str, kind: str, actor: str, data: dict, mail_to: str | None = None) -> int:
    cursor = ctx.db.execute(
        "INSERT INTO item_event (item_id, kind, actor, data, mail, mail_to, at) VALUES (?,?,?,?,?,?,?)",
        (item_id, kind, actor, json.dumps(data), "owed" if mail_to else None, mail_to, ctx.now()),
    )
    ctx.emit("item." + kind, actor, f"{item_id}: {kind} {json.dumps(data)}")
    return int(cursor.lastrowid or 0)


def _write(ctx: Ctx, item_id: str, version: int, **changes: Any) -> None:
    """Change an item only if it is still the version the caller read."""
    columns = ", ".join(f"{name}=?" for name in changes)
    done = ctx.db.execute(
        f"UPDATE item SET {columns}, version=version+1 WHERE id=? AND version=?",
        (*changes.values(), item_id, version),
    )
    if done.rowcount == 0:
        now = get(ctx, item_id)
        if now is None:
            raise Refused(f"there is no {item_id}")
        raise Stale(
            f"{item_id} changed since you looked: you read version {version}, it is now {now['version']}. "
            "Read it again and decide whether your change still makes sense."
        )


def set_status(
    ctx: Ctx, item_id: str, version: int, status: str, actor: str, tell: str | None = None, why: str = ""
) -> None:
    """Move an item. `tell` names who must hear of it.

    The change and the mail it owes are written in ONE row, in one transaction.
    Otherwise a crash between the two would leave a change nobody hears about.
    """
    with ctx.tx():
        item = get(ctx, item_id)
        if item and item["question"] and status == "waiting":
            raise Refused(f"{item_id} has an open question; moving it to waiting would hide it")
        if item and status == "done" and (alive := live_work(ctx, item_id))["live_dispatches"]:
            raise Refused(f"{item_id} still has a live worker: {', '.join(alive['live_dispatches'])}")
        _write(ctx, item_id, version, status=status)
        data = {"from": item["status"] if item else None, "to": status}
        _event(ctx, item_id, "status", actor, data | ({"why": why} if why else {}), tell)


def ask(ctx: Ctx, item_id: str, version: int, text: str, options: list[str], actor: str, tell: str) -> str:
    """Put a question to the owner. A newer question replaces an older one."""
    with ctx.tx():
        question_id = f"{item_id}_q{version + 1}"
        question = {"id": question_id, "text": text, "options": options, "asked_at": ctx.now()}
        _write(ctx, item_id, version, status="needs_you", question_json=json.dumps(question))
        _event(ctx, item_id, "asked", actor, question, tell)
    return question_id


def answer(ctx: Ctx, item_id: str, question_id: str, text: str, tell: str) -> str:
    """The owner's answer. Pressing the button twice is quiet; answering an old question is refused."""
    with ctx.tx():
        # First: is it the same answer again? This comes before the check for an
        # old question, or a double click would get an error for a thing that worked.
        for row in ctx.rows("SELECT data FROM item_event WHERE item_id=? AND kind='answered'", item_id):
            before = json.loads(row["data"])
            if before["question_id"] == question_id and before["answer"] == text:
                return "duplicate"
        item = get(ctx, item_id)
        if item is None:
            raise Refused(f"there is no {item_id}")
        if not item["question"] or item["question"]["id"] != question_id:
            raise Refused(f"{question_id} is not the open question of {item_id} any more")
        _write(ctx, item_id, item["version"], status="working", question_json=None)
        data = {"question_id": question_id, "question": item["question"]["text"], "answer": text}
        _event(ctx, item_id, "answered", "owner", data, tell)
    return "accepted"


# ---- mail that a change owes ----------------------------------------------


def send_owed_mail(ctx: Ctx) -> list[str]:
    """Send what is still owed. Runs after each change and at every start.

    The mail id comes from the event id. If we crash after posting and before
    marking the row, the next try posts the same id and the mailbox keeps one.
    """
    sent = []
    owed = ctx.rows(
        "SELECT e.*, i.title FROM item_event e JOIN item i ON i.id=e.item_id "
        "WHERE e.mail='owed' AND i.session_id=? ORDER BY e.id",
        ctx.session_id,
    )
    for row in owed:
        mail_id = f"item_event_{row['id']}"
        kind = "answer" if row["kind"] == "answered" else "item"
        text = _mail_text(row["item_id"], row["title"], row["kind"], json.loads(row["data"]))
        mailbox.post(
            ctx, mail_id, row["mail_to"], row["actor"], kind, text, trust="owner" if row["actor"] == "owner" else "tool"
        )
        ctx.db.execute("UPDATE item_event SET mail='sent' WHERE id=?", (row["id"],))
        sent.append(mail_id)
    return sent


def _mail_text(item_id: str, title: str, kind: str, data: dict) -> str:
    if kind == "answered":
        return f"The owner answered on {item_id} ({title}). Question: {data['question']} Answer: {data['answer']}"
    if kind == "asked":
        return f"{item_id} ({title}) needs you: {data['text']} Options: {', '.join(data['options'])}"
    return f"{item_id} ({title}) is now {data.get('to', kind)}. {data.get('why', '')}".strip()


# ---- is anything running for it? ------------------------------------------


def live_work(ctx: Ctx, item_id: str) -> dict[str, list[str]]:
    dispatches = ctx.rows(
        "SELECT d.id FROM dispatch d JOIN task t ON t.id=d.task_id WHERE t.item_id=? AND d.state='running'", item_id
    )
    waits = ctx.rows("SELECT id FROM \"trigger\" WHERE item_id=? AND state='on'", item_id)
    return {"live_dispatches": [row["id"] for row in dispatches], "live_triggers": [row["id"] for row in waits]}


def nothing_running(ctx: Ctx, item: dict[str, Any]) -> str | None:
    """The note, from facts alone. The model is not asked whether it is working."""
    alive = live_work(ctx, item["id"])
    if item["status"] == "working" and not alive["live_dispatches"] and not alive["live_triggers"]:
        return NOTE
    return None


def idle_notes(ctx: Ctx) -> list[dict[str, Any]]:
    """Items the bot should hear about now: said once per version, or it becomes noise."""
    return [item for item in all_items(ctx) if nothing_running(ctx, item) and item["noted_version"] != item["version"]]


def noted(ctx: Ctx, item_id: str, version: int) -> None:
    ctx.db.execute("UPDATE item SET noted_version=? WHERE id=? AND version=?", (version, item_id, version))
