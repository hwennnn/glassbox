"""How the simulated clerk chooses a skill and follows it. It sees its prompt and nothing else.

It chooses as a hurried reader does: it counts the words that a request and a line have in common. A real model
understands more than words, but it has the same two weak spots. A line that grabs everything wins too often, and
a line that says nothing is never found.

It also has the weak spot that is called "lost in the middle". Of a very long block it reads the start and the end
with care and skims the middle: it sees the numbered steps there and not the exception below them. A real model
does that now and then. This one always does, so that you can see it.
"""

import re

from lab.model.sim_view import Move, View

SMALL_WORDS = """
a about after an and any are as at be by do for from have if in is it its more need new of on or order our
so take care than that the their them there this to us use was we when which who with
"""
SMALL = frozenset(SMALL_WORDS.split())
FITS = 3  # words in common. With fewer it says that no skill fits
LONG = 6000  # characters. A longer block is skimmed in the middle


def words(text: str) -> set[str]:
    found = re.findall(r"[a-z]+", re.sub(r"ORD-\d+", "", text).lower())
    return {word.removesuffix("s") for word in found} - SMALL


def choose(request: str, index: list[tuple[str, str]]) -> str | None:
    """The first of those with the most words in common, or None."""
    wanted, best, most = words(request), None, FITS - 1
    for name, line in index:
        common = len(wanted & words(f"{name} {line}"))
        if common > most:
            best, most = name, common
    return best


def _task(view: View) -> tuple[int, str]:
    hit = view.last(r"^TASK: ([\s\S]+)")
    return (hit.block, hit[1]) if hit else (0, "")


def _index(view: View) -> tuple[int, list[tuple[str, str]]]:
    for block, role, text in view.texts:
        if role == "system" and text.startswith("SKILLS, one line each"):
            return block, re.findall(r"^- ([a-z-]+): (.+)$", text, re.M)
    return 0, []


def _book(view: View) -> tuple[int, str, dict[str, tuple[str, str]]]:
    for block, role, text in view.texts:
        if role == "system" and text.startswith("SKILLS, all of them"):
            parts = re.findall(r"^SKILL ([a-z-]+)\n(.+)\n([\s\S]+?)(?=\n\nSKILL |\Z)", text, re.M)
            return block, text, {name: (line, steps) for name, line, steps in parts}
    return 0, "", {}


def _steps(view: View) -> tuple[int, str]:
    """The text it works by: the skill it has read, or one out of the book, or what the task itself says."""
    block, goal = _task(view)
    read = view.last(r"^SKILL ([a-z-]+)\n([\s\S]+)", roles=("tool",))
    if read:
        return read.block, read[2]
    place, whole, book = _book(view)
    name = choose(goal, [(name, line) for name, (line, _) in book.items()])
    if name:
        steps, at = book[name][1], whole.index(f"SKILL {name}\n") / len(whole)
        if len(whole) > LONG and 0.25 < at < 0.75:
            steps = "\n".join(line for line in steps.split("\n") if re.match(r"\d\. ", line))
        return place, steps
    return block, goal


def pick(view: View) -> Move | None:
    block, index = _index(view)
    place, goal = _task(view)
    if not index or view.called("skill_read"):
        return None
    name = choose(goal, index)
    if name is None:
        return Move("read a skill", because=[block, place], skip="no line on the shelf fits this request")
    return Move(f"This looks like {name}, so I read that skill.", [("skill_read", {"name": name})], [block, place])


def follow(view: View) -> Move | None:
    """Do what the text says: the order first, then the mail."""
    block, steps = _steps(view)
    asked = re.search(r"ORD-\d+", _task(view)[1])
    status = re.search(r'[Ss]et the order to "(.+?)"', steps)
    if not asked or not status:
        return None
    order, wanted = asked[0], status[1]
    now = view.last(rf"^ORDER {order} \| (.+?) \| (.+?) \| (.+?) \| version (\d+)", roles=("tool",))
    if now is None:
        return Move(f"I look at {order} first.", [("order_get", {"order_id": order})], [block])
    exception = re.search(r'If the title says "(.+?)": set the order to "(.+?)"', steps)
    if exception and exception[1] in now[1].lower():
        wanted = exception[2]
    if now[3] != wanted:
        args = {"order_id": order, "status": wanted, "expect_version": int(now[4])}
        return Move(f'I set {order} to "{wanted}".', [("order_set", args)], [block, now.block])
    letter = re.search(r'Mail the supplier that "(.+?)"', steps)
    if letter and not view.called("mail_send"):
        address = view.last(rf"SUPPLIER {re.escape(now[2])} \| account \S+ \| (\S+)", roles=("tool",))
        if address is None:
            return Move("I need the supplier's address.", [("supplier_list", {})], [block])
        args = {"to": address[1], "subject": f"About {order}", "body": letter[1]}
        return Move(f"I write to {now[2]}.", [("mail_send", args)], [block, address.block])
    return None


# What it writes down after a job for which there was no skill. The first try grabs everything, as first tries do.
NEW_NAME = "lost-parcel"
GREEDY = (
    "Use when anything is wrong with a parcel, a letter, a book or an order: it got lost, never arrived,"
    " came back, or the customer is not happy."
)
NARROW = "Use when a parcel or a letter got lost on its way and never arrived."


def write_it_down(view: View) -> Move | None:
    block, goal = _task(view)
    if "write down" not in goal or view.find(r"^TAKEN: "):
        return None
    status = re.search(r'set the order to "(.+?)"', goal)
    if status is None:
        return None
    refused = view.last(r"^NOT TAKEN: ")
    line, said = (NARROW, "It was too greedy, so I say only what it is for.") if refused else (GREEDY, "")
    steps = f'1. Look at the order first.\n2. Set the order to "{status[1]}".'
    because = [block, refused.block] if refused else [block]
    text = said or "For next time, I write down how this is done."
    return Move(text, [("skill_write", {"name": NEW_NAME, "line": line, "steps": steps})], because)


def done(view: View) -> Move | None:
    return Move("That was everything.", [("finish", {"report": "Done."})], [_task(view)[0]])


RULES = [
    ("pick-a-skill", "one line on the shelf shares the most words with the request", pick),
    ("follow-the-skill", "the text says what to do next", follow),
    ("write-a-skill", "the owner wants it written down for next time", write_it_down),
    ("all-done", "nothing is left that it can see", done),
]
