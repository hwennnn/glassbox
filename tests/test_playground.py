"""The Playground asks the model and nobody else. Real runs of lessons, and then every table is compared."""

import json
import sqlite3
from pathlib import Path

import pytest

from lab import model, paths, playground, replay
from lab.web import Request
from tests.many import play_into

SENDS = ("bank_pay", "text_send", "mail_send")


@pytest.fixture
def played(lab):
    return play_into(lab.supervisor, (3, 1))[3, 1]


def call(conn, method, path, **body):
    raw = playground.router.call(Request(conn, method, path, body=body))
    return raw.status, json.loads(raw.body)


def everything(data: Path) -> dict[str, list]:
    """Every row of every table in every database of the lab, but for the list of tries."""
    rows = {}
    for file in sorted(data.rglob("*.db")):
        db = sqlite3.connect(file)
        for (table,) in db.execute("SELECT name FROM sqlite_master WHERE type = 'table'").fetchall():
            if table not in ("playground_try", "sqlite_sequence"):
                rows[f"{file.name}/{table}"] = db.execute(f'SELECT * FROM "{table}"').fetchall()
        db.close()
    return rows


def steps(conn, run_id):
    return [r["step"] for r in conn.execute("SELECT DISTINCT step FROM model_call WHERE run_id = ?", (run_id,))]


def test_a_try_reaches_no_service_and_no_run(lab, played):
    data = paths.data_dir()
    run_id = played.run_ids[0]
    pay = next(
        r["step"]
        for r in lab.conn.execute(
            "SELECT step FROM journal WHERE run_id = ? AND tool IN ('bank_pay', 'text_send', 'mail_send')", (run_id,)
        )
    )
    _, page = call(lab.conn, "GET", f"/api/playground/{run_id}/{pay}")
    before = everything(data)
    assert any(name.startswith("world") for name in before), "the services keep their rows where we look"
    status, same = call(lab.conn, "POST", "/api/playground", run_id=run_id, step=pay)
    assert status == 200 and any(c["name"] in SENDS for c in same["answer"]["calls"]), "it asks to pay or to send"
    for block in page["blocks"]:
        status, answer = call(lab.conn, "POST", "/api/playground", run_id=run_id, step=pay, off=[block["no"]])
        assert status == 200, answer
    assert everything(data) == before
    _, page = call(lab.conn, "GET", f"/api/playground/{run_id}/{pay}")
    assert len(page["tries"]) == len(page["blocks"]) + 1


def test_a_step_without_an_answer_is_told_in_words(lab, played):
    status, page = call(lab.conn, "GET", f"/api/playground/{played.run_ids[0]}/99")
    assert status == 200 and page["nothing"] == f"Run {played.run_ids[0]} has no step 99"
    assert call(lab.conn, "GET", "/api/playground/nobody/1")[0] == 404
    assert call(lab.conn, "POST", "/api/playground", run_id=played.run_ids[0], step=99)[0] == 404


def test_with_nothing_changed_it_is_the_same_answer_for_the_same_price(lab, played):
    for run_id in played.run_ids:
        for step in steps(lab.conn, run_id):
            _, page = call(lab.conn, "GET", f"/api/playground/{run_id}/{step}")
            status, again = call(lab.conn, "POST", "/api/playground", run_id=run_id, step=step)
            assert status == 200, again
            assert again["answer"] == page["then"]


def test_an_edit_reaches_the_model_and_a_left_out_block_comes_back(lab):
    played = play_into(lab.supervisor, (5, 1), (5, 2))
    seen = set()
    for play in played.values():
        for run_id in play.run_ids:
            for step in steps(lab.conn, run_id):
                _, page = call(lab.conn, "GET", f"/api/playground/{run_id}/{step}")
                for gone in page["dropped"]:
                    if gone["text"] is None:
                        continue
                    status, answer = call(
                        lab.conn, "POST", "/api/playground", run_id=run_id, step=step, back=[gone["no"]]
                    )
                    if status == 200:
                        assert answer["answer"]["tokens"]["prompt"] > page["then"]["tokens"]["prompt"]
                        seen.add(gone["layer"])
                    else:
                        assert "there is room for" in answer["error"]
    assert seen
    task = next(b for b in page["blocks"] if b["layer"] == "task")
    status, _ = call(lab.conn, "POST", "/api/playground", run_id=run_id, step=step, edits={task["no"]: "TASK: nothing"})
    assert status == 200
    tools = next(b for b in page["blocks"] if b["layer"] == "tools")
    status, no = call(lab.conn, "POST", "/api/playground", run_id=run_id, step=step, edits={tools["no"]: "broken"})
    assert status == 400 and "JSON" in no["error"]


def test_a_live_model_is_asked_only_when_it_is_set_up_and_inside_the_cap(lab, played, monkeypatch):
    run_id, asked = played.run_ids[0], []
    answer = json.dumps({"choices": [{"message": {"content": "Hello."}}], "usage": {"prompt_tokens": 100}})
    monkeypatch.setattr(model, "complete", lambda name, request: asked.append(name) or model.parse(answer))
    body = {"run_id": run_id, "step": 1, "mode": "live"}
    monkeypatch.delenv("GLASSBOX_BASE_URL", raising=False)
    assert call(lab.conn, "POST", "/api/playground", **body)[0] == 400
    for name, value in {
        "BASE_URL": "http://127.0.0.1:9",
        "MODEL": "m",
        "PRICE_INPUT": "1",
        "PRICE_OUTPUT": "2",
    }.items():
        monkeypatch.setenv(f"GLASSBOX_{name}", value)
    monkeypatch.setenv("GLASSBOX_SPEND_CAP", "0.0001")
    status, no = call(lab.conn, "POST", "/api/playground", **body)
    assert status == 400 and "is left for the live model" in no["error"] and asked == []
    monkeypatch.setenv("GLASSBOX_SPEND_CAP", "1")
    status, yes = call(lab.conn, "POST", "/api/playground", **body)
    assert status == 200 and asked == ["m"] and yes["answer"]["tokens"]["prompt"] == 100


def test_a_fork_takes_several_changes(lab, played):
    run_id = played.run_ids[0]
    changes = [{"layer": "rules"}, {"layer": "task", "text": "TASK: nothing"}]
    new = replay.fork(lab.conn, run_id, 1, changes=changes)
    assert [o["layer"] for o in new.settings["overrides"]] == ["rules", "task"]
