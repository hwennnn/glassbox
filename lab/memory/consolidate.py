"""The nightly tidy-up. The model drafts; code checks; code writes.

The run that drafts has no tools. The worst it can do is write a bad draft, and
a bad draft is refused. Lines that go out move to an archive file; they are not
deleted.
"""

import json
import re
from typing import Any

from lab.bot import home
from lab.bot.ctx import Ctx
from lab.memory import notes, provenance
from lab.memory.recall import COMMON

ARCHIVE = "memory/archive.md"
KEEP_AT_LEAST = 60  # below this many facts a tidy-up may take out only a fifth
DATE = re.compile(r"\(\d{1,2} \w{3}\)")
NAME = re.compile(r"\b[A-Z][a-z]+\b")


def begin(ctx: Ctx, chat_id: str, home_dir: str) -> str:
    """Take a snapshot of the notes. The chat may go on writing; the draft is about what was here now."""
    tidy_id = ctx.new_id("tidy")
    ctx.db.execute(
        "INSERT INTO tidy_up (id, chat_id, base_ref, draft_json, checks_json, state, why, at) "
        """VALUES (?,?,?,'{"remove": [], "add": []}','[]','draft','no answer yet',?)""",
        (tidy_id, chat_id, ctx.put(home.read(home_dir, notes.PATH)), ctx.now()),
    )
    return tidy_id


def snapshot(ctx: Ctx, tidy_id: str) -> str:
    row = ctx.row("SELECT base_ref FROM tidy_up WHERE id=?", tidy_id)
    return ctx.get(row["base_ref"]) if row else ""


def save_draft(ctx: Ctx, tidy_id: str, reply: str) -> None:
    """What the model wrote, read as data. Nothing in the home changes here."""
    try:
        wanted = json.loads(reply)
        parsed: dict[str, Any] = {"remove": list(wanted.get("remove", [])), "add": list(wanted.get("add", []))}
        for new in parsed["add"]:
            new["line"], new["from"]  # noqa: B018  a missing field is a draft we cannot read
    except (ValueError, TypeError, KeyError, AttributeError):
        parsed = {"remove": [], "add": [], "unreadable": reply[:200]}
    ctx.db.execute("UPDATE tidy_up SET draft_json=? WHERE id=? AND state='draft'", (json.dumps(parsed), tidy_id))
    ctx.emit("tidy.drafted", "bot", f"{tidy_id}: remove {len(parsed['remove'])}, add {len(parsed['add'])}")


def check(before: str, now_on_disk: str, wanted: dict) -> list[dict]:
    """Every rule is plain code over the snapshot and the draft. One failed rule refuses the whole draft."""
    facts, gone, added = notes.facts_in(before), wanted["remove"], wanted["add"]
    touched = gone + [line for new in added for line in new["from"]]
    changed = [line for line in touched if line in facts and line not in now_on_disk.splitlines()]
    strangers = [line for line in touched if line not in facts]
    undated = [line for line in gone if not DATE.search(line)]
    limit = max(len(facts) // 5, len(facts) - KEEP_AT_LEAST, 1)
    # A line that lives on in a joined line is not lost, so it does not count.
    lost = [line for line in gone if not any(line in new["from"] for new in added)]
    mixed = [new["line"] for new in added if len({_names(line) for line in new["from"]}) > 1]
    unsourced = [new["line"] for new in added if not new["from"]]
    # Every stranger behind the old lines must stand on the new one, by name.
    laundered = [
        new["line"]
        for new in added
        if set().union(*(notes.marks(line) for line in new["from"])) - notes.marks(new["line"])
    ]
    secret = [new["line"] for new in added if provenance.looks_secret(new["line"])]

    def rule(words: str, bad: list[Any], note: str = "") -> dict:
        return {"rule": words, "ok": not bad, "note": note or ("; ".join(map(str, bad)) if bad else "ok")}

    return [
        rule("The draft can be read", ["not JSON"] if "unreadable" in wanted else []),
        rule("Every line it touches is a copy of a line that exists", strangers),
        rule("No line it touches changed since the snapshot", changed),
        rule("A line without a date is never taken out", undated),
        rule("It takes out at most a fifth", lost if len(lost) > limit else [], f"{len(lost)} out, {limit} allowed"),
        rule("A new line names the lines it comes from", unsourced),
        rule("It joins only lines about the same names", mixed),
        rule("A line from outside stays marked as from outside", laundered),
        rule("No new line looks like a secret", secret),
    ]


def _names(line: str) -> frozenset[str]:
    """Words with a capital, without dates and small words such as "The".

    A first word like "Closing" counts as a name too. So the rule refuses some
    good joins. That costs a duplicate line; joining two people costs a fact.
    """
    return frozenset(name for name in NAME.findall(DATE.sub("", line)) if name.lower() not in COMMON)


def apply(ctx: Ctx, tidy_id: str) -> str:
    """Check the draft against the file as it is NOW, and write all of it or none of it."""
    row = ctx.row("SELECT t.*, c.home FROM tidy_up t JOIN chat c ON c.id=t.chat_id WHERE t.id=?", tidy_id)
    if row is None or row["state"] != "draft":
        return row["state"] if row else "refused"
    wanted, before, home_dir = json.loads(row["draft_json"]), ctx.get(row["base_ref"]), row["home"]
    on_disk = home.read(home_dir, notes.PATH)
    if _was_written(home_dir, on_disk, wanted):
        # A worker wrote the file and died before the row was saved. A file cannot be rolled back, so we look.
        home.note_version(ctx, row["chat_id"], notes.PATH, on_disk, "tidy_up")
        return _close(ctx, tidy_id, check(before, before, wanted), "applied", "it was already in the file")
    checks = check(before, on_disk, wanted)
    failed = [one for one in checks if not one["ok"]]
    if failed:
        return _close(ctx, tidy_id, checks, "refused", "; ".join(one["rule"] for one in failed) + " (failed)")

    # Lines the chat wrote since the snapshot are not in the draft, and they stay: we edit the current file.
    lines = [line for line in on_disk.splitlines() if line not in wanted["remove"]]
    lines += [new["line"] for new in wanted["add"] if new["line"] not in lines]
    if wanted["remove"]:
        archive = home.read(home_dir, ARCHIVE) or "# Archive\n"
        kept = [line for line in wanted["remove"] if line not in archive.splitlines()]
        home.write(ctx, row["chat_id"], home_dir, ARCHIVE, archive + "".join(line + "\n" for line in kept), "tidy_up")
    if not home.replace(ctx, row["chat_id"], home_dir, notes.PATH, on_disk, "\n".join(lines) + "\n", "tidy_up"):
        return _close(ctx, tidy_id, checks, "refused", "MEMORY.md changed at the last moment; the newer change wins")
    return _close(ctx, tidy_id, checks, "applied", "every check passed")


def _was_written(home_dir: str, on_disk: str, wanted: dict) -> bool:
    lines, archive = on_disk.splitlines(), home.read(home_dir, ARCHIVE).splitlines()
    gone = all(line in archive and line not in lines for line in wanted["remove"])
    return bool(wanted["remove"]) and gone and all(new["line"] in lines for new in wanted["add"])


def _close(ctx: Ctx, tidy_id: str, checks: list[dict], state: str, why: str) -> str:
    ctx.db.execute(
        "UPDATE tidy_up SET state=?, why=?, checks_json=? WHERE id=?", (state, why, json.dumps(checks), tidy_id)
    )
    ctx.emit("tidy." + state, "memory", f"{tidy_id}: {why}")
    return state


def undo(ctx: Ctx, tidy_id: str, home_dir: str) -> None:
    """One tidy-up is one change, so it can be taken back as one: put back what it removed, take out what it added."""
    row = ctx.row("SELECT * FROM tidy_up WHERE id=? AND state='applied'", tidy_id)
    if row is None:
        return
    wanted = json.loads(row["draft_json"])
    added = [new["line"] for new in wanted["add"]]
    kept = "\n".join(line for line in home.read(home_dir, notes.PATH).splitlines() if line not in added) + "\n"
    text, _ = notes.put_back(ctx.get(row["base_ref"]), kept)
    home.write(ctx, row["chat_id"], home_dir, notes.PATH, text, "owner")
    ctx.emit("tidy.undone", "owner", f"{tidy_id} was taken back")
