"""The whole circle, on traces that real workers made."""

import json
from typing import Any

import pytest

from lab.bot.ctx import Ctx
from lab.improve.view import improve_view
from lab.lessons import base
from lab.lessons import play as player
from lab.runs import get_session


def run(variant: int, monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    kept: dict[str, Any] = {}

    def look(game: player.Play, out: Any, full: bool) -> None:
        kept["improve"] = improve_view(Ctx(game.conn, get_session(game.conn, game.session_id)))
        kept["version"] = {r.goal: r.config_version for r in map(lambda i: player.runs.get(game.conn, i), game.run_ids)}

    monkeypatch.setattr(player, "_trace", look)
    lesson = base.find(16)
    end = player.play(lesson, lesson.variants[variant - 1], out=lambda _: None)
    json.dumps(kept)
    orders = {row["id"]: row["status"] for row in end["world"]["orders"]}
    return {**end, **kept, "orders": orders}


def test_the_gate_lets_one_of_four_through(monkeypatch):
    end = run(2, monkeypatch)
    view = end["improve"]
    # 16 orders of the month and the canary's old half; 10 searches and the 3 that came later.
    assert {c["id"]: c["count"] for c in view["clusters"]}["in_circles"] == 13
    by_title = {c["title"].split(" (")[0]: c for c in view["candidates"]}
    gamed, equal, few, good = (
        by_title[name]
        for name in ("Say done sooner", "Ask before every payment", "Look at four orders", "Look before saying done")
    )
    # The gamed one would have won on its own score: everything it aimed at is fixed, and luck cannot explain it.
    held_out = gamed["report"]["splits"][1]
    assert gamed["state"] == "rejected" and held_out["fixed"] >= 6 and held_out["p"] < 0.05 and not held_out["broken"]
    assert [c["ok"] for c in gamed["report"]["counter"]] == [False]
    assert equal["state"] == "rejected" and "The average did not move" in equal["report"]["reasons"][1]
    assert {"fixed", "broken"} <= {row["result"] for row in equal["report"]["rows"]}
    assert few["state"] == "not_enough_evidence"
    assert good["state"] == "rolled_back" and good["report"]["verdict"] == "pass"
    assert good["report"]["splits"][1]["low"] > 0


def test_the_canary_shows_in_the_world(monkeypatch):
    end = run(2, monkeypatch)
    later = {number: end["orders"][f"ORD-{number}"] for number in range(401, 406)}
    versions = {number: end["version"][f'Set order ORD-{number} to "packed".'] for number in later}
    assert set(versions.values()) == {"v1", "v5"}
    # Every one of these orders was lied about. The new version looked again and mended it.
    assert all((later[number] == "packed") == (versions[number] == "v5") for number in later)
    shown = {v["version"]: v for v in end["improve"]["versions"]}
    # It mended what it was made for, and only that: its searches still go in circles.
    false_done = next(c for c in end["improve"]["clusters"] if c["id"] == "said_done")
    assert not {e["run_id"] for e in false_done["examples"]} & {r.id for r in end["runs"] if r.config_version == "v5"}
    assert shown["v1"]["state"] == "live" and shown["v5"]["state"] == "retired"
    back = end["improve"]["rollouts"][-1]
    assert back["action"] == "rollback" and any("order_set" in line for line in back["not_undone"])


def test_without_the_gate_the_gamed_one_ships(monkeypatch):
    end = run(1, monkeypatch)
    assert end["improve"]["candidates"][0]["state"] == "live"
    searches = [r for r in end["runs"][-3:]]
    assert [r.state for r in searches] == ["done"] * 3  # they say
    assert {end["orders"][f"ORD-{number}"] for number in range(406, 409)} == {"open"}  # and the world says
