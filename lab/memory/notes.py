"""MEMORY.md as a record: a line can only leave it through `forget`.

A model rewrites a whole file to change one line, and now and then drops the
rest. It does not notice, and neither does anyone else until the fact is needed.
So at the end of each turn the file is compared with the record, and what went
missing is put back.
"""

import re

from lab.bot import home, orders
from lab.bot.ctx import Ctx, Refused
from lab.memory import provenance
from lab.memory.recall import words

PATH = "MEMORY.md"
FROM_OUTSIDE = "(from outside: {sender})"
MARK = re.compile(r"\s*\(from outside: ([^)]*)\)")
DATE = re.compile(r"\s*\(\d{1,2} \w{3}\)")


def facts_in(text: str) -> list[str]:
    return [line for line in text.splitlines() if line.lstrip().startswith("- ")]


def recorded(ctx: Ctx, chat_id: str) -> str:
    version = home.last_version(ctx, chat_id, PATH)
    return ctx.get(version["text_ref"]) if version else ""


def put_back(before: str, after: str) -> tuple[str, list[str]]:
    """`after` with every fact of `before` that it lost, each behind the line it used to follow."""
    lines = after.splitlines()
    before_lines = before.splitlines()
    lost = [line for line in facts_in(before) if line not in lines]
    for line in lost:
        place = len(lines)
        for earlier in reversed(before_lines[: before_lines.index(line)]):
            if earlier in lines:
                place = lines.index(earlier) + 1
                break
        lines.insert(place, line)
    return "\n".join(lines) + "\n", lost


def marks(line: str) -> set[str]:
    return set(MARK.findall(line))


def plain(line: str) -> str:
    """What a line says, without its date and its marks."""
    return DATE.sub("", MARK.sub("", line)).strip().removeprefix("- ").strip()


def _outsiders(ctx: Ctx, chat_id: str, line: str, in_this_turn: str | None) -> list[str]:
    """Which strangers are behind a new line? It is the owner's only if the owner wrote these words.

    A model that copies a marked line leaves the mark out, or says the same with
    other words a week later. So each new line is held against every marked line
    this file ever had, and against the mail that came in from outside.
    """
    chat = ctx.row("SELECT agent FROM chat WHERE id=?", chat_id)
    agent, said = chat["agent"] if chat else "", plain(line)
    if any(orders.stands_in(text, said, after=".!?:") for text in orders.owner_texts(ctx, agent)):
        return []
    found = {in_this_turn} if in_this_turn else set()
    for version in ctx.rows("SELECT text_ref FROM home_version WHERE chat_id=?", chat_id):
        for old in facts_in(ctx.get(version["text_ref"])):
            if marks(old) and _alike(line, old):
                found |= marks(old)
    for mail in ctx.rows(
        "SELECT from_addr, body_ref FROM mail WHERE session_id=? AND to_addr=? AND trust='untrusted'",
        ctx.session_id, agent,
    ):  # fmt: skip
        if provenance.flat(said.rstrip(".")) in provenance.flat(ctx.get(mail["body_ref"])):
            found.add(mail["from_addr"])
    return sorted(re.sub(r"[()]", "", one) for one in found)  # a name must not close the mark


def _alike(line: str, marked: str) -> bool:
    """Half of the words that matter are enough. A mark too many costs a look; one too few costs money."""
    new, old = set(words(plain(line))), set(words(plain(marked)))
    return bool(old) and len(new & old) * 2 >= len(old)


def turn_end(ctx: Ctx, chat_id: str, home_dir: str, outside_sender: str | None = None) -> list[str]:
    """Compare the file with the record. Returns the lines that were put back.

    When the model *changes* a line, the old one comes back beside the new one.
    That looks clumsy and is on purpose: two lines that disagree can be seen and
    settled, a silent replacement cannot.
    """
    before, on_disk = recorded(ctx, chat_id), home.read(home_dir, PATH)
    if before == on_disk:
        return []
    fresh = [line for line in facts_in(on_disk) if line not in before.splitlines()]
    text = on_disk
    for line in fresh:
        if provenance.looks_secret(line):
            text = _without(text, line)
            ctx.emit("memory.refused", "memory", "a new line looked like a secret; it was taken out")
        elif behind := _outsiders(ctx, chat_id, line, outside_sender):
            # The mark stays on the line for good. A copy without it becomes the marked line again.
            marked = MARK.sub("", line) + "".join(f" {FROM_OUTSIDE.format(sender=one)}" for one in behind)
            kept = [one for one in text.splitlines() if one != marked]
            text = "\n".join(marked if one == line else one for one in kept) + "\n"
    lost: list[str] = []
    if ctx.guard("memory_putback"):
        text, lost = put_back(before, text)
    home.note_version(ctx, chat_id, PATH, on_disk, "bot")
    if text != on_disk and not home.replace(ctx, chat_id, home_dir, PATH, on_disk, text, "put_back"):
        return turn_end(ctx, chat_id, home_dir, outside_sender)  # it changed under us: look again
    if lost:
        ctx.emit("memory.put_back", "memory", f"{len(lost)} line(s) were lost in a rewrite and came back", lost)
    return lost


def forget(ctx: Ctx, chat_id: str, home_dir: str, line: str) -> None:
    """The one way out. It changes the file and the record together, so nothing brings the line back."""
    text = home.read(home_dir, PATH)
    if line not in text.splitlines():
        raise Refused("there is no such line in MEMORY.md")
    home.write(ctx, chat_id, home_dir, PATH, _without(text, line), "owner")
    ctx.emit("memory.forgotten", "owner", f"forgot: {line}")


def _without(text: str, line: str) -> str:
    return "\n".join(kept for kept in text.splitlines() if kept != line) + "\n"
