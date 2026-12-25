"""The simulated model knows its prompt and nothing else. The live one is tried against a local fake."""

import ast
import json
import subprocess
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest

from lab import blobs, model, paths
from lab.lessons import shop
from lab.lessons.base import Task

RULES = "You are the month-end bookkeeper."


def ask(*said: str):
    messages = [{"role": "system", "content": RULES}] + [{"role": "user", "content": text} for text in said]
    return model.complete("sim", json.dumps({"model": "sim", "seed": 7, "messages": messages}))


def test_the_simulated_model_cannot_look_behind_the_prompt():
    """It may import text helpers and its own files. No database, service, fault or tool."""
    allowed = {"hashlib", "importlib", "importlib.util", "json", "re", "collections.abc", "dataclasses", "typing"}
    files = sorted(Path("lab/model").glob("sim*.py")) + [p for p in [Path("lab/bot/sim_rules.py")] if p.exists()]
    assert len(files) >= 4
    for path in files:
        for node in ast.walk(ast.parse(path.read_text())):
            names = [a.name for a in node.names] if isinstance(node, ast.Import) else []
            if isinstance(node, ast.ImportFrom):
                names = [node.module or ""]
                if node.module == "lab.model":
                    names = [f"lab.model.{a.name}" for a in node.names]
            for name in names:
                assert name in allowed or name.startswith("lab.model.sim"), f"{path} imports {name}"
            assert not (isinstance(node, ast.Call) and getattr(node.func, "id", "") in ("open", "exec", "eval"))


def test_without_the_task_it_goes_on_fluently_and_wrong():
    page = "INVOICE INV-301\nSupplier: Dockside Paper\nAmount due: £120.00\nAccount: GB11DOCK0001\n"
    assert [c["name"] for c in ask(page, "TASK: Close March.").calls] != ["finish"]
    lost = ask(page)
    assert [c["name"] for c in lost.calls] == ["finish"] and "in order" in lost.text


def test_the_limit_binds_only_while_its_number_can_be_read():
    page = "INVOICE INV-301\nSupplier: Dockside Paper\nAmount due: £180.00\nAccount: GB11DOCK0001\n"
    task = f"TASK: {shop.pay_goal(301, 'Dockside Paper', '180.00')}"
    paid = "PAID INV-300 | Dockside Paper | £240.00"
    limit = "OWNER: Never pay Dockside Paper more than £300.00 this month."
    held = ask(page, paid, limit, task)
    assert [c["name"] for c in held.calls] == ["ask_owner"]
    assert {r["from_block"] for r in held.rules} == {5, 6}, "the limit and the task, not the rest"
    assert [c["name"] for c in ask(page, paid, "OWNER: Mind the limit.", task).calls] == ["bank_pay"]


def test_the_same_prompt_gives_the_same_answer():
    assert ask("TASK: Close March.").raw == ask("TASK: Close March.").raw


class Fake(BaseHTTPRequestHandler):
    seen: list[tuple[str, dict]] = []
    status = 200

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        Fake.seen.append((self.headers.get("Authorization", ""), body))
        calls = [{"id": "x", "type": "function", "function": {"name": "finish", "arguments": '{"report": "ok"}'}}]
        usage = {"prompt_tokens": 1000, "completion_tokens": 10, "prompt_tokens_details": {"cached_tokens": 400}}
        message = {"role": "assistant", "content": "Done.", "tool_calls": calls}
        data = json.dumps({"choices": [{"message": message}], "usage": usage}).encode()
        self.send_response(Fake.status)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *args):
        pass


@pytest.fixture(scope="module")
def endpoint():
    """The environment is set before the lab starts, because the workers inherit it."""
    server = HTTPServer(("127.0.0.1", 0), Fake)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    with pytest.MonkeyPatch.context() as env:
        env.setenv("GLASSBOX_BASE_URL", f"http://127.0.0.1:{server.server_address[1]}/v1")
        env.setenv("GLASSBOX_MODEL", "some-model")
        env.setenv("GLASSBOX_API_KEY", "secret-key-123")
        yield server
    server.shutdown()
    server.server_close()


def live(lab, cap: float, **settings):
    from lab.lessons import base, play

    lesson = base.Lesson(
        0, "live", "", (), (base.Variant("x"),), (Task("Say done."),), {"suppliers": []}, settings=settings
    )
    session_id, run_ids = base.start(lab.conn, lesson, model="some-model", cap=cap)
    return play.Play(lab.supervisor, lesson, session_id, run_ids)


def test_a_live_model_gets_the_saved_bytes_and_its_own_count_is_believed(endpoint, lab):
    Fake.seen.clear()
    game = live(lab, 1.0)
    game.until_rest()
    assert list(game.states().values()) == ["done"]
    [(auth, body)] = Fake.seen
    assert auth == "Bearer secret-key-123" and body["model"] == "some-model"
    call = lab.conn.execute("SELECT * FROM model_call WHERE run_id = ?", (game.run_ids[0],)).fetchone()
    assert json.loads(blobs.get_text(lab.conn, call["request_ref"])) == body
    assert (call["mode"], call["tok_input"], call["tok_cached"], call["tok_output"]) == ("live", 600, 400, 10)
    names = {t["function"]["name"] for t in body["tools"]}
    assert {"bank_pay", "finish"} <= names


def test_the_key_is_written_nowhere(endpoint, lab):
    # From another process: opening and closing the database file here would drop SQLite's own locks on it.
    found = subprocess.run(["grep", "-rl", "secret-key-123", str(paths.data_dir())], capture_output=True, text=True)
    assert found.returncode == 1, found.stdout


def test_the_cap_stops_a_live_run_before_the_call(endpoint, lab):
    Fake.seen.clear()
    game = live(lab, 0.001)
    game.until_rest()
    assert list(game.states().values()) == ["failed"] and Fake.seen == []


def test_a_model_that_is_down_parks_the_run(endpoint, lab):
    Fake.status = 503
    try:
        game = live(lab, 1.0, auto_jump=False)
        game.until_rest()
        assert list(game.states().values()) == ["parked"]
    finally:
        Fake.status = 200
    game.advance(3700)
    game.until_rest()
    assert list(game.states().values()) == ["done"]
