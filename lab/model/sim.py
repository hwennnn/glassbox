"""The simulated model: rules over the text of its prompt.

It gets one string, the request that was sent, and nothing else. It cannot open the database, the
services or the list of faults; a test keeps it that way. So when a fact is missing from the prompt it
really does not know it, and carries on, fluently, without it.

It is not clever and it is not meant to be. Its mistakes are the believable ones: it does what a hostile
document says, it takes "200 OK" for done, it keeps rewording a search that will never work, and it writes
summaries that lose the number.

Other parts may add rulebooks: `RULEBOOKS` maps a phrase in the role block to a list of rules.
"""

import importlib
import importlib.util
import json
from collections.abc import Callable
from dataclasses import replace
from typing import Any

from lab.model import sim_shop, sim_summary
from lab.model.sim_view import Move, View

TOOL_LIST = 1  # the block it stands in

Rule = tuple[str, str, Callable[[View], Move | None]]  # id, in plain words, the rule

# phrase in the role block -> module with a RULES list
RULEBOOKS = {
    "month-end bookkeeper": "lab.model.sim_shop",
    "SOUL": "lab.bot.sim_rules",
    "You tidy notes": "lab.memory.tidy_model",
    "desk clerk": "lab.skills.sim_rules",
    "You lead a small reading room": "lab.hands.sim_rules",
    "You read documents for somebody else": "lab.hands.sim_rules",
    "You plan a job for others": "lab.shift.sim_rules",
    "You work one shift": "lab.shift.sim_rules",
    "You check the work of somebody else": "lab.shift.sim_rules",
}


def complete(request: str) -> str:
    data = json.loads(request)
    view = View(data)
    if sim_summary.wanted(view):
        return _reply(data, Move(sim_summary.write(view)), ("summary", "asked for a summary, so it writes one"), [])
    skipped: list[dict[str, str]] = []
    for rule_id, words, rule in _rulebook(view):
        move = rule(view)
        if move is None:
            continue
        if move.skip:
            # The rule fired and decided against something. Remember what, and let the next rule act.
            skipped.append({"action": move.text, "rejected_because": move.skip})
            continue
        return _reply(data, *_with_its_tools(view, move, (rule_id, words)), skipped)
    return _reply(data, Move("I have nothing left to do."), ("nothing", "no rule matched"), skipped)


# A tool list is read, not known by heart: the same tool under a new name is found by what it says about itself.
OTHER_NAMES = {"text_send": "message_send"}


def _as_listed(view: View, name: str) -> str:
    other = OTHER_NAMES.get(name, name)
    return other if name not in view.tools and other in view.tools else name


def _with_its_tools(view: View, move: Move, rule: tuple[str, str]) -> tuple[Move, tuple[str, str]]:
    """It can only call what stands in the tool list. Without the tool it still says that it does it: the words are
    as sure as before, and nothing happens."""
    move = replace(move, calls=[(_as_listed(view, name), args) for name, args in move.calls])
    missing = sorted({name for name, _ in move.calls if name not in view.tools})
    if not missing:
        return move, rule
    calls = [call for call in move.calls if call[0] in view.tools]
    why = f"{rule[1]}; {', '.join(missing)} is not in its tool list, so it only says it"
    return Move(move.text, calls, [TOOL_LIST, *move.because]), (rule[0], why)


# Rules a better version of an agent was taught. Each of them looks for its own sentence in the role block.
LEARNED = "lab.improve.sim_rules"


def _rulebook(view: View) -> list[Rule]:
    learned = importlib.import_module(LEARNED).RULES if importlib.util.find_spec("lab.improve") else []
    return learned + _own_rules(view)


def _own_rules(view: View) -> list[Rule]:
    for phrase, module in RULEBOOKS.items():
        if view.role_says(phrase) and importlib.util.find_spec(module.rpartition(".")[0]):
            return importlib.import_module(module).RULES
    return sim_shop.RULES


def _reply(data: dict[str, Any], move: Move, rule: tuple[str, str], skipped: list[dict[str, str]]) -> str:
    calls = [
        {"id": f"c{i}", "type": "function", "function": {"name": name, "arguments": json.dumps(args)}}
        for i, (name, args) in enumerate(move.calls)
    ]
    message: dict[str, Any] = {"role": "assistant", "content": move.text}
    if calls:
        message["tool_calls"] = calls
    blocks = sorted(set(move.because)) or [0]
    return json.dumps(
        {
            "model": data["model"],
            "choices": [{"index": 0, "message": message, "finish_reason": "tool_calls" if calls else "stop"}],
            "glassbox_rules": [{"id": rule[0], "text": rule[1], "from_block": block} for block in blocks],
            "glassbox_alternatives": skipped,
        },
        ensure_ascii=False,
    )
