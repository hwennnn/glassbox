"""The simulated model knows its prompt and nothing else. The live one is tried against a local fake."""

import ast
import json
import subprocess
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest

from lab import blobs, model, paths, runs
from lab.closer import CLOSER, RULES
from lab.lessons import shop
from lab.lessons.base import Task

TOOLS = [tool.schema() for tool in CLOSER.tools]


def ask(*said: str, rules: str = RULES, tools: list = TOOLS):
    messages = [{"role": "system", "content": rules}] + [{"role": "user", "content": text} for text in said]
    return model.complete("sim", json.dumps({"model": "sim", "seed": 7, "messages": messages, "tools": tools}))


def test_the_simulated_model_cannot_look_behind_the_prompt():
    """It may import text helpers and its own files. No database, service, fault or tool."""
    allowed = {"hashlib", "importlib", "importlib.util", "json", "re", "collections.abc", "dataclasses", "typing"}
    files = [
        *sorted(Path("lab/model").glob("sim*.py")),
        *(Path(f"lab/{part}/sim_rules.py") for part in ("bot", "skills", "hands", "shift")),
    ]
    assert len(files) >= 7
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


def test_without_the_tool_list_it_says_that_it_pays_and_nothing_happens():
    task = f"TASK: {shop.pay_goal(301, 'Dockside Paper', '180.00')}"
    whole, bare = ask(task), ask(task, tools=[])
    assert [c["name"] for c in whole.calls] == ["bank_pay"]
    assert bare.text == whole.text and not bare.calls
    assert 1 in {r["from_block"] for r in bare.rules} and "bank_pay is not in its tool list" in bare.rules[0]["text"]
    some = [t for t in TOOLS if t["function"]["name"] != "mail_send"]
    assert [c["name"] for c in ask(task, tools=some).calls] == ["bank_pay"]


def test_without_its_rules_it_does_only_what_the_task_says():
    """Each sentence is there for a habit: the ledger, the late deliveries, going to sleep, saying that it is done."""
    assert "chase late orders" in str(ask("TASK: Close March.").calls)
    assert "chase late orders" not in str(ask("TASK: Close March.", rules="").calls)
    end = "TASK: Say hello."
    assert [c["name"] for c in ask(end).calls] == ["finish"] and not ask(end, rules="").calls
    down = [{"role": "tool", "content": "NOT SENT: the bank is away"}, {"role": "user", "content": end}]
    for rules, calls in ((RULES, ["wait"]), ("", [])):
        messages = [{"role": "system", "content": rules}, *down]
        reply = model.complete("sim", json.dumps({"model": "sim", "messages": messages, "tools": TOOLS}))
        assert [c["name"] for c in reply.calls] == calls and "come back in an hour" in reply.text


def test_without_its_plan_it_forgets_what_nobody_mentions_any_more():
    seen = ("I have read M1.", "ORD-77 is late", "TASK: Close March, and mail the owner a report.")
    plan = "PLAN\n- read the mail\n- chase late orders\n- mail the owner a report"
    assert [c["name"] for c in ask(plan, *seen).calls] == ["order_get"]
    assert [c["name"] for c in ask(*seen).calls] == ["finish"]


def test_the_same_prompt_gives_the_same_answer():
    assert ask("TASK: Close March.").raw == ask("TASK: Close March.").raw


class Fake(BaseHTTPRequestHandler):
    seen: list[tuple[str, dict]] = []
    status = 200
    first_call: tuple[str, str] | None = None  # what it asks for before it has seen any result
    page: str | None = None  # sent as it is, instead of a reply
    tokens = 1000

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        Fake.seen.append((self.headers.get("Authorization", ""), body))
        name, arguments = "finish", '{"report": "ok"}'
        if Fake.first_call and not any(m["role"] == "tool" for m in body["messages"]):
            name, arguments = Fake.first_call
        calls = [{"id": "x", "type": "function", "function": {"name": name, "arguments": arguments}}]
        usage = {"prompt_tokens": Fake.tokens, "completion_tokens": 10, "prompt_tokens_details": {"cached_tokens": 400}}
        message = {"role": "assistant", "content": "Done.", "tool_calls": calls}
        data = json.dumps({"choices": [{"message": message}], "usage": usage}).encode()
        if Fake.page is not None:
            data = Fake.page.encode()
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
        env.setenv("GLASSBOX_PRICE_INPUT", "15")
        env.setenv("GLASSBOX_PRICE_OUTPUT", "75")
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


@pytest.fixture
def fake(endpoint):
    yield Fake
    Fake.status, Fake.first_call, Fake.page, Fake.tokens = 200, None, None, 1000


def test_the_key_is_written_nowhere(fake, lab):
    # Also when the provider says it back: "Incorrect API key provided: ..."
    fake.status, fake.page = 401, '{"error": "Incorrect API key provided: secret-key-123"}'
    game = live(lab, 1.0, auto_jump=False)
    game.until_rest()
    assert "Incorrect API key provided: (the key)" in runs.get(lab.conn, game.run_ids[0]).wait_reason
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


def test_a_page_that_is_no_reply_is_no_answer(fake, lab):
    fake.page = "<html>please log in</html>"
    game = live(lab, 1.0, auto_jump=False)
    game.until_rest()
    assert list(game.states().values()) == ["parked"] and not lab.seen(game, "worker.crashed")
    lab.conn.execute("UPDATE wait SET state = 'done'")


@pytest.mark.parametrize(
    "name, arguments",
    [
        ("file_append", '{"path": "../../x.txt", "line": "hi"}'),
        ("file_append", '{"path": "", "line": "hi"}'),
        ("file_read", '{"path": "", "offset": 0}'),
        ("wait", '{"mail_from": "", "hours": 99999999999, "reason": "r"}'),
        ("wait", '{"mail_from": "", "hours": -5, "reason": "r"}'),
        ("bank_pay", "{broken"),
    ],
)
def test_a_bad_argument_is_an_error_for_the_model_and_not_for_the_worker(fake, lab, name, arguments):
    fake.first_call = (name, arguments)
    game = live(lab, 1.0)
    game.until_rest()
    assert list(game.states().values()) == ["done"] and not lab.seen(game, "worker.crashed")
    assert any(e["summary"].startswith(f"{name}: ERROR") for e in lab.seen(game, "phase.result"))


def test_the_cap_counts_real_prices(fake, lab):
    """50,000 tokens at $15 a million are $0.75. Two of those do not fit under a dollar."""
    fake.seen.clear()
    fake.tokens, fake.first_call = 50_000, ("doc_search", '{"query": "a"}')
    game = live(lab, 1.0)
    game.until_rest()
    run = runs.get(lab.conn, game.run_ids[0])
    assert run.budget_used == pytest.approx(len(fake.seen) * (50_000 * 15 + 10 * 75) / 1e6)
    assert len(fake.seen) == 2, "the second call began below the cap; the provider counted more than we did"
    assert run.state == "done"


def test_without_prices_there_is_no_live_session(fake, lab, monkeypatch):
    monkeypatch.delenv("GLASSBOX_PRICE_INPUT")
    with pytest.raises(ValueError, match="GLASSBOX_PRICE_INPUT"):
        live(lab, 1.0)
