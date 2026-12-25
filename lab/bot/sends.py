"""Replies on their way out. The row is written before the send.

After a crash a row can still say `pending`. Then nobody knows whether the reply
arrived: the crash may have come before the send or after it. So it becomes
`unknown`, is shown as unknown, and is not sent again by itself.
"""

from collections.abc import Callable

from lab.bot.ctx import Ctx

NO_REPLY = "NO_REPLY"


class Rejected(Exception):
    """The other side answered, and the answer was no. Nothing was delivered."""


def is_silence(text: str) -> bool:
    """NO_REPLY counts only when it is the whole reply. Beside other words it is just a word."""
    return text.strip() == NO_REPLY


def send(
    ctx: Ctx,
    send_id: str,
    chat_id: str,
    to: str,
    text: str,
    deliver: Callable[[str, str], str],
) -> str:
    """Send once and return the state it ended in. Asking again for the same id sends nothing."""
    before = ctx.row("SELECT state FROM send WHERE id=?", send_id)
    if before:
        return before["state"]
    quiet = is_silence(text)
    ctx.db.execute(
        "INSERT INTO send (id, session_id, chat_id, to_addr, text, state, why, run_id, step, at) "
        "VALUES (?,?,?,?,?,?,?,?,?,?)",
        (
            send_id,
            ctx.session_id,
            chat_id,
            to,
            text,
            "silent" if quiet else "pending",
            "NO_REPLY was the whole reply" if quiet else "written down before the send",
            ctx.run_id,
            ctx.step,
            ctx.now(),
        ),
    )
    if quiet:
        ctx.emit("reply.silent", "bot", "NO_REPLY: the bot looked and has nothing to say")
        return "silent"
    try:
        answer = deliver(send_id, text)
    except Rejected as no:
        return _settle(ctx, send_id, "rejected", str(no))
    except (TimeoutError, ConnectionError) as lost:
        # No answer is not a no. The other side may have done it before the line went dead.
        return _settle(ctx, send_id, "unknown", f"no answer came back: {lost}")
    return _settle(ctx, send_id, "accepted", answer)


def _settle(ctx: Ctx, send_id: str, state: str, why: str) -> str:
    ctx.db.execute("UPDATE send SET state=?, why=? WHERE id=? AND state='pending'", (state, why, send_id))
    ctx.emit(
        "reply." + state, "bot", f"{send_id}: {why}", status={"accepted": "ok", "unknown": "unknown"}.get(state, "fail")
    )
    return state


def recover(ctx: Ctx, chat_id: str) -> list[str]:
    """After a restart: every row still pending is of unknown outcome. Say so."""
    left = [row["id"] for row in ctx.rows("SELECT id FROM send WHERE chat_id=? AND state='pending'", chat_id)]
    for send_id in left:
        _settle(ctx, send_id, "unknown", "the worker died after writing this down; it may or may not have been sent")
    return left
