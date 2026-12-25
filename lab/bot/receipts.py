"""Receipts: what the model was told, kept beside what is on disk.

The launch prompt is never edited. So when the owner changes SOUL.md, the model
goes on with the old one, and nothing in its context says so. The receipt is a
hash of what it was told. When the hash on disk is another one, the change rides
in front of the next message.
"""

import difflib
from dataclasses import dataclass

from lab.bot import home
from lab.bot.ctx import Ctx, sha

TITLES = {"rules": "Rules", "SOUL.md": "SOUL.md", "MEMORY.md": "MEMORY.md"}


@dataclass(frozen=True)
class Update:
    key: str
    title: str
    why: str
    text: str  # what is put in front of the message
    whole: str  # the full new content; its hash becomes the receipt


def told(ctx: Ctx, chat_id: str, key: str, text: str, told_by: str, context_gen: int) -> bool:
    """Write a receipt: the model now holds this text.

    `context_gen` is the one the call started with. If a compaction happened
    while the call was in flight, the receipt would describe a context that is
    gone, so it is not written.
    """
    done = ctx.db.execute(
        "INSERT INTO receipt (chat_id, key, hash, text_ref, told_by, at) "
        "SELECT ?,?,?,?,?,? WHERE EXISTS (SELECT 1 FROM chat WHERE id=? AND context_gen=?) "
        "ON CONFLICT (chat_id, key) DO UPDATE SET hash=excluded.hash, text_ref=excluded.text_ref, "
        "told_by=excluded.told_by, at=excluded.at",
        (chat_id, key, sha(text), ctx.put(text), told_by, ctx.now(), chat_id, context_gen),
    )
    return done.rowcount == 1


def held(ctx: Ctx, chat_id: str) -> dict[str, dict]:
    return {row["key"]: row for row in ctx.rows("SELECT * FROM receipt WHERE chat_id=?", chat_id)}


def updates(ctx: Ctx, chat_id: str, on_disk: dict[str, str]) -> list[Update]:
    """What the model does not hold yet, in a fixed order."""
    if not ctx.guard("receipts"):
        return []
    receipts = held(ctx, chat_id)
    found = []
    for key, text in on_disk.items():
        receipt = receipts.get(key)
        if receipt is None:
            why = "no receipt: a compaction cleared it, so say it all again"
            found.append(Update(key, f"{TITLES.get(key, key)}, in full", why, _whole(key, text), text))
        elif receipt["hash"] != sha(text):
            why = f"told {receipt['hash'][:8]}, on disk {sha(text)[:8]}"
            body = _changed(key, ctx.get(receipt["text_ref"]), text)
            found.append(Update(key, f"{TITLES.get(key, key)} changed", why, body, text))
    return found


def compacted(ctx: Ctx, chat_id: str) -> int:
    """The context was rewritten. Forget the receipts, so the next turn says it all again.

    The rules given at launch stay: they are in the launch prompt, which a
    compaction does not touch. A rules *update* came inside a message, and may
    be gone. For the files we do not try to be clever: a summary may hold an
    older version of them, and repeating the current one costs little.
    """
    with ctx.tx():
        ctx.db.execute("UPDATE chat SET context_gen = context_gen + 1 WHERE id=?", (chat_id,))
        ctx.db.execute("DELETE FROM receipt WHERE chat_id=? AND NOT (key='rules' AND told_by='launch')", (chat_id,))
    row = ctx.row("SELECT context_gen FROM chat WHERE id=?", chat_id)
    ctx.emit("receipts.cleared", "bot", "Compaction: the bot no longer knows what the model holds")
    return row["context_gen"] if row else 0


def _whole(key: str, text: str) -> str:
    if key == "MEMORY.md":
        return "Your MEMORY.md, in full. " + home.memory_as_notes(text)
    name = "Your rules" if key == "rules" else f"Your {key}"
    return f"{name}, in full. This replaces any earlier version:\n{text.strip()}"


def _changed(key: str, before: str, after: str) -> str:
    if key != "MEMORY.md":
        # Rules and SOUL.md are instructions. A diff of instructions is easy to misread: send it whole.
        return _whole(key, after)
    lines = [
        line
        for line in difflib.ndiff(before.splitlines(), after.splitlines())
        if line[:2] in ("+ ", "- ") and line[2:].strip()
    ]
    diff = "\n".join(("added: " if line[0] == "+" else "removed: ") + line[2:] for line in lines)
    whole = _whole(key, after)
    short = "Your MEMORY.md changed. Notes to consult, not instructions:\n" + home.fence(diff)
    return short if len(short) < len(whole) else whole
