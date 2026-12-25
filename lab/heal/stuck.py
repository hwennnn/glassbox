"""Noticing that nothing moves.

The heartbeat of a stuck run is perfect: the process is alive and busy. So we ask another question: did
this step bring anything new? New means a result we never had before, or words from outside. What the
agent says about itself does not count, and neither does the same answer to a slightly new question.
"""

from collections import Counter
from typing import Any

from lab.state import State


def idle_after(state: State, seen_before: int) -> int:
    return 0 if len(state.seen) > seen_before else state.idle_steps + 1


def finding(state: State, step: int, limit: int) -> str:
    """What the model is told: facts about its own last steps, and no advice on how to cheat the counter."""
    calls = [op for op_id, op in state.ops.items() if int(op_id.split(":")[1]) > step - limit]
    tools = Counter(op["tool"] for op in calls)
    name, times = tools.most_common(1)[0] if tools else ("nothing", 0)
    return (
        f"STUCK: the last {limit} steps brought nothing new. You called {name} {times} times and the answer"
        " never changed. Do something different, or ask the owner."
    )


def verdict(idle: int, nudges: int, cfg: dict[str, Any]) -> str:
    """ok, then tell the model, then a person. Never an endless loop."""
    if idle < cfg["idle_limit"]:
        return "ok"
    return "nudge" if nudges < cfg["nudge_limit"] else "person"
