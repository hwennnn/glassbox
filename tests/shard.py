"""`pytest --shard 2/8` runs the second of eight parts. Together the parts are the whole suite, with no test twice.

A file stays in one part, because its tests share a running lab. Three files are cut finer:
the crash matrix and lesson 16 by test, and the pages by lesson. A new file needs nothing here. When one part gets
slow, write the seconds of its file in SECONDS (CI prints the slowest tests of each part).
"""

import re

import pytest

SECONDS = {
    "tests/bot/test_lessons.py": 26,
    "tests/test_docs.py::16": 26,
    "tests/improve/test_luck_page.py": 24,
    "tests/bot/test_know_how_hands_shift.py": 23,
    "tests/test_traces.py": 17,
    "tests/test_sql.py": 16,
    "tests/test_lessons.py": 16,
    "tests/test_turns.py": 15,
    "tests/improve/test_lesson_16.py": 12,
    "tests/test_docs.py::15": 12,
    "tests/test_processes.py": 12,
    "tests/test_policy.py": 10,
    "tests/test_replay.py": 10,
    "tests/test_server.py": 9,
    "tests/monitor/test_fleet.py": 8,
    "tests/test_heal.py": 8,
    "tests/bot/test_server.py": 8,
    "tests/monitor/test_monitor.py": 7,
    "tests/test_running_for_real.py": 6,
    "tests/improve/test_secret_cases.py": 6,
    "tests/test_effects.py": 5,
    "tests/test_docs.py": 3,
    "tests/test_crash_matrix.py": 0.5,
}
USUAL = 2.0


def unit(item: pytest.Item) -> str:
    file = item.nodeid.split("::")[0]
    if file.endswith(("test_crash_matrix.py", "test_lesson_16.py")):
        return item.nodeid
    if file.endswith("test_docs.py"):
        number = re.search(r"\[(?:lessons/)?0?(\d+)", item.nodeid)
        return f"{file}::{number[1] if number else 'rest'}"
    return file


def weight(name: str) -> float:
    return SECONDS.get(name, SECONDS.get(name.split("::")[0], USUAL))


def part_of(units: list[str], parts: int) -> dict[str, int]:
    """The heaviest first, each to the part that has the least to do. The same on every computer."""
    load = [0.0] * parts
    where = {}
    for name in sorted(set(units), key=lambda u: (-weight(u), u)):
        least = load.index(min(load))
        where[name] = least
        load[least] += weight(name)
    return where


def keep(items: list[pytest.Item], wanted: str) -> tuple[list[pytest.Item], list[pytest.Item]]:
    part, parts = (int(n) for n in wanted.split("/"))
    if not 1 <= part <= parts:
        raise pytest.UsageError(f"--shard {wanted}: there is no such part")
    where = part_of([unit(item) for item in items], parts)
    mine = [item for item in items if where[unit(item)] == part - 1]
    return mine, [item for item in items if where[unit(item)] != part - 1]
