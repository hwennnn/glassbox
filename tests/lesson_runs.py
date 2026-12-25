"""Runs of the lessons, shared between the tests. A run takes about a second and always ends the same way."""

from functools import cache
from typing import Any

from lab.lessons import base, play


@cache
def run(number: int, variant: int) -> dict[str, Any]:
    lines: list[str] = []
    result = play.show(base.find(number), variant, out=lines.append, full=True)
    result["trace"] = "\n".join(lines)
    result["state"] = [r.state for r in result["runs"]]
    result["cost"] = sum(r.budget_used for r in result["runs"])
    return result
