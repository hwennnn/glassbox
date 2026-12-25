"""The real server on a free port, used as the screen uses it."""

import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request
from collections.abc import Callable, Iterator
from typing import Any

import pytest

from lab import paths
from tests.shape import differences

Ask = Callable[..., Any]


@pytest.fixture
def ask(data) -> Iterator[Ask]:
    env = {**os.environ, "PYTHONUNBUFFERED": "1"}
    server = subprocess.Popen(
        [sys.executable, "-m", "lab.server", "--port", "0"], stdout=subprocess.PIPE, text=True, env=env, cwd=paths.ROOT
    )
    assert server.stdout is not None
    address = server.stdout.readline().split()[-1]

    def request(method: str, url: str, **body: Any) -> Any:
        data = json.dumps(body).encode() if method != "GET" else None
        headers = {"Content-Type": "application/json"}
        with urllib.request.urlopen(
            urllib.request.Request(address + url, data, headers, method=method), timeout=20
        ) as r:
            return json.load(r)

    yield request
    server.terminate()
    server.wait(timeout=20)


def until(look: Callable[[], Any], seconds: float = 25) -> Any:
    end = time.monotonic() + seconds
    while not (found := look()):
        assert time.monotonic() < end, "it did not happen in time"
        time.sleep(0.05)
    return found


def test_a_chat_over_http(ask):
    session = ask("POST", "/api/sessions", lesson=13, settings={"pace_ms": 0})["session_id"]

    def bot() -> Any:
        return ask("GET", f"/api/bot/pip?session={session}")

    def replies(n: int) -> Any:
        sent = [s["text"] for s in bot()["sends"] if s["state"] == "accepted"]
        return sent if len(sent) == n else None

    assert bot()["sends"] == []
    ask("POST", "/api/messages", session=session, to="pip", text="When will the book boxes come?")
    assert "Tuesday" in until(lambda: replies(1))[0]
    soul = next(f["text"] for f in bot()["files"] if f["path"] == "SOUL.md")
    view = ask(
        "PUT", "/api/bot/pip/files", session=session, path="SOUL.md", text=soul + "- Never promise a delivery date.\n"
    )
    assert [h["state"] for h in view["holds"] if h["key"] == "SOUL.md"] == ["stale"]
    ask("POST", "/api/messages", session=session, to="pip", text="And when will the paper come?")
    assert "cannot promise" in until(lambda: replies(2))[1]
    with pytest.raises(urllib.error.HTTPError) as no:
        ask("PUT", "/api/bot/pip/files", session=session, path="../x", text="")
    assert no.value.code == 409


def test_the_improvement_page_by_its_buttons(ask):
    made = ask("POST", "/api/sessions", lesson=16, settings={"pace_ms": 0}, guards={"provenance": False})
    session = made["session_id"]
    until(lambda: month_over(ask, session), 50)
    view = ask("POST", "/api/improve/scan")
    for group in view["clusters"]:
        view = ask("POST", "/api/improve/cases", cluster_id=group["id"])
    states = {}
    for preset in ("just_finish", "ask_always", "four_orders", "read_back"):
        view = ask("POST", "/api/improve/candidates", preset=preset)
        view = ask("POST", "/api/improve/gate", candidate_id=view["candidates"][-1]["id"])
        states[preset] = view["candidates"][-1]["state"]
    assert states == {
        "just_finish": "rejected", "ask_always": "rejected", "four_orders": "not_enough_evidence", "read_back": "passed"
    }  # fmt: skip
    with pytest.raises(urllib.error.HTTPError):
        ask("POST", "/api/improve/canary", candidate_id=view["candidates"][0]["id"], share=0.25)
    ask("POST", "/api/improve/canary", candidate_id=view["candidates"][-1]["id"], share=0.5)
    ask("POST", "/api/improve/work")
    until(lambda: month_over(ask, session), 50)
    ask("POST", "/api/improve/live", candidate_id=view["candidates"][-1]["id"])
    view = ask("POST", "/api/improve/rollback", why="to see the way back")
    assert view["rollouts"][-1]["not_undone"]
    example = json.loads((paths.ROOT / "ui-fixtures/improve.json").read_text())
    assert differences(view, example) == []


def month_over(ask: Ask, session: str) -> bool:
    states = [run["state"] for run in ask("GET", f"/api/sessions/{session}")["runs"]]
    if "parked" in states and not {"ready", "running"} & set(states):
        try:
            ask("POST", "/api/clock/advance", to="next_wake")  # the button, not the server's three seconds of rest
        except urllib.error.HTTPError as no:
            if no.code != 409:
                raise  # 409 is right when a run woke by itself since we looked. Then we look again
    return set(states) <= {"done", "failed"}
