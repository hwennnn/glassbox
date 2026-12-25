"""A lesson that is played for its text tells the same story each time, also when the workers start at odd moments."""

import random
import re
import subprocess

import pytest

from lab.lessons import base, play

LATE = "import runpy, sys, time; time.sleep({}); runpy.run_module('lab.worker', run_name='__main__')"


@pytest.fixture
def odd_starts(monkeypatch):
    start = subprocess.Popen

    def oddly(command, **how):
        if "lab.worker" in command:
            command = [command[0], "-c", LATE.format(random.choice([0, 0.1, 0.3])), *command[3:]]
        return start(command, **how)

    monkeypatch.setattr("lab.supervisor.subprocess.Popen", oddly)


def told(number: int, variant: int) -> str:
    lines: list[str] = []
    play.show(base.find(number), variant, out=lines.append, full=True)
    return re.sub(r"process \d+", "process", "\n".join(lines))


# 2: killed twice. 4: frozen and thawed. 12: two runs at once. 14: a chat beside a worker.
@pytest.mark.parametrize(("number", "variant"), [(2, 1), (4, 1), (12, 1), (14, 2)])
def test_the_same_lesson_tells_the_same_story(number, variant, odd_starts):
    assert told(number, variant) == told(number, variant)
