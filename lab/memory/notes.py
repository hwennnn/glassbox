"""MEMORY.md as a record: a line can only leave it through `forget`.

A model rewrites a whole file to change one line, and now and then drops the
rest. It does not notice, and neither does anyone else until the fact is needed.
So at the end of each turn the file is compared with the record, and what went
missing is put back.
"""

from lab.bot import home
from lab.bot.ctx import Ctx, Refused
from lab.memory import provenance

PATH = "MEMORY.md"
FROM_OUTSIDE = "(from outside: {sender})"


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
        elif outside_sender:
            # The turn was started by someone who is not the owner. The mark stays on the line for good.
            text = text.replace(line, f"{line} {FROM_OUTSIDE.format(sender=outside_sender)}")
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
