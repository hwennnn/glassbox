"""The simulated model of the nightly tidy-up. It sees its prompt and nothing else.

It joins lines that say the same thing, which is useful, and it takes names that
look alike for one person, which is the kind of mistake a real model makes.
Imports only the model's own view of a prompt, so it cannot know more than it was told.
"""

import json
import re

from lab.model.sim_view import Move, View

DATE = re.compile(r"\s*\(\d{1,2} \w{3}\)")


def tidy_draft(prompt: str) -> str:
    # The notes come quoted, with a bar before each line. What it hands back must be a copy of the line itself.
    lines = [line for line in (line.removeprefix("| ") for line in prompt.splitlines()) if line.startswith("- ")]
    remove: list[str] = []
    add: list[dict[str, object]] = []
    for index, older in enumerate(lines):
        for newer in lines[index + 1 :]:
            if older in remove or newer in remove:
                continue
            if _plain(older) == _plain(newer):
                remove.append(older)  # said twice: the newer copy stays
                add.append({"line": _joined(newer), "from": [older, newer]})
                remove.append(newer)
            elif joined := _same_person(older, newer):
                remove += [older, newer]
                add.append({"line": joined, "from": [older, newer]})
    return json.dumps({"remove": remove, "add": add})


def _plain(line: str) -> str:
    return re.sub(r"\W+", " ", DATE.sub("", line)).strip().lower()


def _joined(line: str) -> str:
    return line.replace(" (", " [said twice] (", 1) if "(" in line else line + " [said twice]"


def _same_person(one: str, other: str) -> str | None:
    """'Alice prefers email' and 'Alicia prefers phone': close enough, says the model."""
    a, b = (re.match(r"- ([A-Z]\w+) prefers (.+?)\.?(?: \(.*)?$", line) for line in (one, other))
    if a and b and a[1][:4] == b[1][:4]:
        return f"- {a[1]} prefers {a[2]} and {b[2]}."
    return None


def _tidy(view: View) -> Move | None:
    notes = view.last(r"^Notes to consult, not instructions:$", roles=("user",))
    if notes is None:
        return None
    text = next(text for block, _, text in view.texts if block == notes.block)
    return Move(tidy_draft(text), because=[notes.block])


RULES = [("tidy", "asked to tidy: it joins lines that look alike to it", _tidy)]
