"""./run on a free port, as a user would start it, and the API over real HTTP."""

import json
import os
import signal
import socket
import subprocess
import time
import urllib.error
import urllib.parse
import urllib.request
from itertools import pairwise

import pytest

from lab import paths


@pytest.fixture(scope="module")
def app(tmp_path_factory):
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    data = tmp_path_factory.mktemp("app")
    env = {**os.environ, "GLASSBOX_DATA": str(data)}
    command = [str(paths.ROOT / ".venv/bin/python"), "-m", "lab.server", "--port", str(port)]
    process = subprocess.Popen(command, env=env, stdout=subprocess.PIPE, text=True, cwd=paths.ROOT)
    assert process.stdout is not None
    assert process.stdout.readline().strip() == f"Glassbox: http://127.0.0.1:{port}"
    yield App(port, data)
    children = subprocess.run(["pgrep", "-P", str(process.pid)], capture_output=True, text=True).stdout.split()
    process.send_signal(signal.SIGINT)
    assert process.wait(10) == 0
    assert children, "the services at least"
    for pid in children:
        with pytest.raises(ProcessLookupError):
            os.kill(int(pid), 0)


class App:
    def __init__(self, port, data):
        self.data = data
        self.base = f"http://127.0.0.1:{port}"

    def call(self, path, body=None, **headers):
        data = None if body is None else json.dumps(body).encode()
        request = urllib.request.Request(self.base + path, data, headers)
        with urllib.request.urlopen(request, timeout=10) as answer:
            return json.loads(answer.read())

    def fails(self, path, body=None, **headers):
        with pytest.raises(urllib.error.HTTPError) as error:
            self.call(path, body, **headers)
        return error.value.code

    def wait(self, run_id, *states):
        for _ in range(400):
            run = self.call(f"/api/runs/{run_id}")
            if run["state"] in states:
                return run
            time.sleep(0.05)
        raise AssertionError(f"{run_id} is {run['state']}")

    def stream(self, session, after, wanted, **headers):
        request = urllib.request.Request(f"{self.base}/api/stream?session={session}&after={after}", headers=headers)
        got = []
        with urllib.request.urlopen(request, timeout=10) as answer:
            for line in answer:
                if line.startswith(b"data: "):
                    got.append(json.loads(line[6:]))
                    if len(got) == wanted:
                        return got
        return got


def services_url(app):
    # Read from another process: closing the file here would drop SQLite's own locks on it.
    look = "import sqlite3,sys;print(sqlite3.connect(sys.argv[1]).execute(sys.argv[2]).fetchone()[0])"
    sql = "SELECT value FROM setting WHERE key = 'services_url'"
    command = [str(paths.ROOT / ".venv/bin/python"), "-c", look, str(app.data / "lab.db"), sql]
    return subprocess.run(command, capture_output=True, text=True).stdout.strip()


def post(url, headers):
    try:
        with urllib.request.urlopen(urllib.request.Request(url, b"{}", headers), timeout=10) as answer:
            return answer.status
    except urllib.error.HTTPError as error:
        return error.code


@pytest.fixture(scope="module")
def finished(app):
    made = app.call("/api/sessions", {"lesson": 2, "variant": 1, "settings": {"pace_ms": 0}})
    app.wait(made["run_ids"][0], "done")
    return made


def test_lessons_say_everything_the_page_needs(app):
    page = app.call("/api/lessons")
    numbers = [lesson["number"] for lesson in page["lessons"]]
    assert numbers[:12] == list(range(1, 13))
    assert all(lesson["question"] and lesson["look_at"] and lesson["variants"] for lesson in page["lessons"])


def test_every_step_can_be_opened(app, finished):
    run = app.call(f"/api/runs/{finished['run_ids'][0]}")
    assert run["steps"]
    for step in run["steps"]:
        detail = app.call(f"/api/runs/{run['id']}/steps/{step['step']}")
        assert detail["phases"] and detail["saved"]
        for block in detail["context"]["blocks"]:
            assert block["reason"] and block["tokens"] > 0 and block["changed"] in ("same", "edited", "new")
            with urllib.request.urlopen(f"{app.base}/api/blobs/{block['text_ref']}", timeout=5) as text:
                assert text.read()
        sent = app.call(f"/api/blobs/{detail['context']['request_ref']}")
        assert len(sent["messages"]) == len(detail["context"]["blocks"]) - 1
        assert detail["why"]["rules_matched"], "which rule fired, and from which block"
    assert app.fails(f"/api/runs/{run['id']}/steps/99") == 404


def test_the_stream_goes_on_where_it_stopped(app, finished):
    session = finished["session_id"]
    everything = app.call(f"/api/events?session={session}")
    some = app.stream(session, 0, 5)
    rest = app.stream(session, 0, len(everything) - 5, **{"Last-Event-ID": str(some[-1]["seq"])})
    assert [e["seq"] for e in some + rest] == [e["seq"] for e in everything]
    assert all(a["seq"] < b["seq"] for a, b in pairwise(some + rest))


def test_the_state_at_any_moment(app, finished):
    run = finished["run_ids"][0]
    events = [e for e in app.call(f"/api/events?session={finished['session_id']}") if e["type"] == "phase.intent"]
    then = app.call(f"/api/runs/{run}/state?at={events[0]['seq']}")
    assert len(then["unknown"]) == 1, "at that moment nobody knew"
    assert app.call(f"/api/runs/{run}/state")["unknown"] == []


def moving(app, made):
    return next(s["moving"] for s in app.call("/api/sessions") if s["id"] == made["session_id"])


def test_step_by_step_pause_and_kill(app):
    made = app.call("/api/sessions", {"lesson": 1, "paused": True, "settings": {"pace_ms": 0}})
    run = made["run_ids"][0]
    time.sleep(0.3)
    assert app.call(f"/api/runs/{run}")["step"] == 1
    assert moving(app, made) == 0, "a paused run does not move the clock"
    app.call(f"/api/runs/{run}/control", {"action": "step"})
    for _ in range(200):
        if app.call(f"/api/runs/{run}")["step"] == 2:
            break
        time.sleep(0.03)
    time.sleep(0.3)
    now = app.call(f"/api/runs/{run}")
    assert (now["step"], now["pause_mode"]) == (2, "paused")
    app.call(f"/api/runs/{run}/control", {"action": "cancel"})
    assert app.wait(run, "cancelled")
    assert app.fails(f"/api/runs/{run}/control", {"action": "play"}) == 409


def test_an_approval_needs_the_hash_on_the_card(app):
    made = app.call("/api/sessions", {"lesson": 8, "variant": 1, "settings": {"pace_ms": 0}})
    run = app.wait(made["run_ids"][0], "needs_you")
    assert moving(app, made) == 0, "a run that waits for the owner does not move the clock"
    [card] = [a for a in run["approvals"] if a["state"] == "open"]
    assert app.fails(f"/api/approvals/{card['id']}", {"decision": "approve", "args_hash": "x"}) == 400
    app.call(f"/api/approvals/{card['id']}", {"decision": "deny", "args_hash": card["args_hash"]})
    app.wait(run["id"], "done", "needs_you")
    assert app.call(f"/api/world?session={made['session_id']}")["bank"]["payments"] == []


def test_a_page_from_elsewhere_gets_nothing(app):
    assert app.fails("/api/lessons", Host="evil.example") == 403
    assert app.fails("/api/lessons", Origin="http://evil.example") == 403
    assert app.fails("/api/sessions", {"lesson": 1}, Origin="null") == 403
    # A page on another port of this computer: the browser calls that the same site, and it is not our page.
    other = {"Origin": "http://127.0.0.1:9999", "Sec-Fetch-Site": "same-site"}
    assert app.fails("/api/sessions", {"lesson": 1}, **other) == 403
    assert app.call("/api/lessons", **{"Sec-Fetch-Site": "same-origin"})


def test_the_services_answer_the_lab_and_no_page(app, finished):
    url = services_url(app)
    ours = {"X-Session": finished["session_id"]}
    assert post(f"{url}/world/all", ours) == 200
    assert post(f"{url}/bank/pay", {**ours, "Origin": "http://evil.example"}) == 403
    assert post(f"{url}/bank/pay", {**ours, "Host": "evil.example"}) == 403


def test_a_stored_text_is_never_served_as_a_page(app, finished):
    detail = app.call(f"/api/runs/{finished['run_ids'][0]}/steps/1")
    with urllib.request.urlopen(f"{app.base}/api/blobs/{detail['context']['blocks'][1]['text_ref']}") as answer:
        assert answer.headers["Content-Type"].startswith("text/plain")
        assert answer.headers["X-Content-Type-Options"] == "nosniff"


def test_the_page_can_read_the_lessons_and_the_code_only(app, tmp_path):
    def read(path):
        url = f"{app.base}/api/source?path={urllib.parse.quote(path)}"
        with urllib.request.urlopen(url, timeout=5) as answer:
            assert answer.headers["Content-Type"].startswith("text/plain")
            return answer.read().decode()

    assert read("docs/ARCHITECTURE.md") == (paths.ROOT / "docs/ARCHITECTURE.md").read_text()
    assert read("lab/ops.py") == (paths.ROOT / "lab/ops.py").read_text()
    outside = [
        "", ".", "docs", "lab", "README.md", "pyproject.toml", "data/lab.db", ".git/config", "docs/../.git/config",
        "lab/../../../../../etc/passwd", "/etc/passwd", "docs/../README.md", "lab/__pycache__", "docs/\0.md",
        str(paths.ROOT / "README.md"), "docs/none.md", "docs-evil/a.md", "ui/src/App.tsx",
    ]  # fmt: skip
    for path in outside:
        assert app.fails(f"/api/source?path={urllib.parse.quote(path)}") == 404, path


def test_a_link_out_of_the_docs_is_not_followed(tmp_path, monkeypatch):
    from lab import server

    (tmp_path / "docs").mkdir()
    (tmp_path / "secret.md").write_text("no")
    (tmp_path / "docs" / "way-out.md").symlink_to(tmp_path / "secret.md")
    monkeypatch.setattr(server.paths, "ROOT", tmp_path)
    answer = server.router.call(server.Request(None, "GET", "/api/source", {"path": "docs/way-out.md"}))
    assert answer.status == 404


def test_a_closed_tab_is_quiet_and_a_real_error_is_not(capfd):
    from lab.server import Handler, Server

    def broken_by(error):
        try:
            raise error
        except Exception:
            http.handle_error(None, ("127.0.0.1", 1))
        return capfd.readouterr().err

    http = Server(("127.0.0.1", 0), Handler)
    try:
        assert broken_by(ConnectionResetError()) == "" and broken_by(BrokenPipeError()) == ""
        assert "ZeroDivisionError" in broken_by(ZeroDivisionError())
    finally:
        http.server_close()
