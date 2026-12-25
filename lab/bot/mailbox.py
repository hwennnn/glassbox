"""The bot's mailbox: at least once, in batches, one reader at a time.

Mail is saved first and handed over second. A batch is handed again, unchanged,
until the reader acknowledges it. So a crash can repeat mail and never lose it.
"""

from lab.bot.ctx import Ctx, Refused

FYI_WAIT = 2.0  # simulated seconds an FYI waits for others before it wakes the bot


def post(
    ctx: Ctx,
    mail_id: str,
    to: str,
    sender: str,
    type: str,
    text: str,
    trust: str = "untrusted",
) -> bool:
    """Save one mail. The sender picks the id, so posting twice is one mail. False: it was there.

    `trust` is what the caller knows about the way the mail came in. Whoever
    forgets to say it gets the careful answer: a stranger, whatever the name is.
    """
    sender = " ".join(sender.split())  # a name with a line end in it could write a line of its own
    waits = type == "fyi" and not _others_wait(ctx, to)
    if type != "fyi":
        because = f"a {type} wakes at once"
    elif waits:
        because = "an FYI waits 2 s so that others can join it"
    else:
        because = "joined the mail that was already waiting"
    with ctx.tx():
        if ctx.row("SELECT 1 FROM mail WHERE id=?", mail_id):
            ctx.emit("mail.duplicate", sender, f"{mail_id} was here before; nothing new is queued")
            return False
        seq = ctx.emit(
            "mail.received", sender, f"{type} from {sender}: {text[:80]}", {"mail_id": mail_id, "text": text}
        )
        ctx.db.execute(
            "INSERT INTO mail (id, session_id, to_addr, from_addr, type, body_ref, trust, origin_event, because, at) "
            "VALUES (?,?,?,?,?,?,?,?,?,?)",
            (mail_id, ctx.session_id, to, sender, type, ctx.put(text), trust, seq, because, ctx.now()),
        )
    return True


def _others_wait(ctx: Ctx, to: str) -> bool:
    return bool(ctx.row("SELECT 1 FROM mail WHERE session_id=? AND to_addr=? AND state='queued'", ctx.session_id, to))


def wakes_at(ctx: Ctx, to: str) -> float | None:
    """When the queue should wake its reader, computed from the rows. No timer to lose."""
    if ctx.row("SELECT 1 FROM delivery WHERE session_id=? AND to_addr=? AND state='open'", ctx.session_id, to):
        return ctx.now()  # a batch is out and was never acknowledged
    row = ctx.row(
        "SELECT MIN(CASE WHEN type='fyi' THEN at + ? ELSE at END) AS at FROM mail "
        "WHERE session_id=? AND to_addr=? AND state='queued'",
        FYI_WAIT,
        ctx.session_id,
        to,
    )
    return row["at"] if row else None


def _reader_gen(ctx: Ctx, chat_id: str) -> int:
    row = ctx.row("SELECT reader_gen FROM chat WHERE id=?", chat_id)
    if row is None:
        raise Refused(f"there is no chat {chat_id}")
    return row["reader_gen"]


def _check_reader(ctx: Ctx, chat_id: str, reader_gen: int) -> None:
    """The reader's number is the lease of its run, which goes up at every takeover.

    A higher number takes the mailbox over. A lower one is a worker that froze
    and woke up: it may not read, and may not acknowledge what others handle now.
    """
    current = _reader_gen(ctx, chat_id)
    if reader_gen > current:
        ctx.db.execute("UPDATE chat SET reader_gen=? WHERE id=?", (reader_gen, chat_id))
    elif reader_gen < current:
        raise Refused(f"reader {reader_gen} is old; reader {current} has this mailbox now")


def take(ctx: Ctx, chat_id: str, to: str, reader_gen: int) -> tuple[str, list[dict]] | None:
    """The next batch, or None when nothing is due.

    While a batch is open the answer is that same batch, even if more mail came.
    A reader that crashed half way must see what it saw before.
    """
    with ctx.tx():
        _check_reader(ctx, chat_id, reader_gen)
        open_one = ctx.row(
            "SELECT * FROM delivery WHERE session_id=? AND to_addr=? AND state='open'", ctx.session_id, to
        )
        if open_one:
            ctx.db.execute("UPDATE delivery SET times=times+1, reader_gen=? WHERE id=?", (reader_gen, open_one["id"]))
            mail = _mail_of(ctx, open_one["id"])
            ctx.emit(
                "mail.replayed", "mailbox", f"{open_one['id']}: the same {len(mail)} again, it was never acknowledged"
            )
            return open_one["id"], mail
        due = wakes_at(ctx, to)
        if due is None or due > ctx.now():
            return None
        delivery_id = ctx.new_id("del")
        ctx.db.execute(
            "INSERT INTO delivery (id, session_id, to_addr, reader_gen, state, handed_at) VALUES (?,?,?,?,'open',?)",
            (delivery_id, ctx.session_id, to, reader_gen, ctx.now()),
        )
        # Everything that waits goes along: once the bot is awake, an FYI is free.
        ctx.db.execute(
            "UPDATE mail SET state='handed', delivery_id=? WHERE session_id=? AND to_addr=? AND state='queued'",
            (delivery_id, ctx.session_id, to),
        )
        mail = _mail_of(ctx, delivery_id)
        ctx.emit("mail.handed", "mailbox", f"{delivery_id}: {len(mail)} mail in one turn", [m["id"] for m in mail])
        return delivery_id, mail


def _mail_of(ctx: Ctx, delivery_id: str) -> list[dict]:
    mail = ctx.rows("SELECT * FROM mail WHERE delivery_id=? ORDER BY at, rowid", delivery_id)
    return [{**row, "text": ctx.get(row["body_ref"])} for row in mail]


def acknowledge(ctx: Ctx, chat_id: str, delivery_id: str, reader_gen: int) -> None:
    """The reader has saved what it did with the batch. Saying so twice is fine."""
    with ctx.tx():
        _check_reader(ctx, chat_id, reader_gen)
        closed = ctx.db.execute("UPDATE delivery SET state='acked' WHERE id=? AND state='open'", (delivery_id,))
        if closed.rowcount:
            ctx.db.execute("UPDATE mail SET state='acked' WHERE delivery_id=?", (delivery_id,))
            ctx.emit("mail.acknowledged", "bot", f"{delivery_id} is done with")
