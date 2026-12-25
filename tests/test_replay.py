"""Replay reads. Fork runs. The disk is a copy, and the journal knows better."""

import pytest

from lab import replay, runs, volume
from lab.lessons import base, shop
from lab.lessons.base import Task

BILLS = shop.month((701, "Dockside Paper", "120.00"), (702, "Lantern Press", "80.00"))


@pytest.fixture(scope="module")
def played(lab):
    game = lab.begin(Task("Close March."), world=BILLS, faults=[("after_result", {"tool": "bank_pay"}, 1)])
    game.until_rest()
    assert list(game.states().values()) == ["done"]
    return game


def count(lab, table):
    return lab.conn.execute(f"SELECT count(*) AS n FROM {table}").fetchone()["n"]


def test_replay_needs_no_model_and_no_service(lab, played, monkeypatch):
    def nobody(*args, **kwargs):
        raise AssertionError("a replay asked somebody")

    from lab import model
    from lab.tools import client

    for place, name in ((model, "complete"), (client, "post"), (client, "ask"), (client, "world")):
        monkeypatch.setattr(place, name, nobody)
    calls, entries = count(lab, "model_call"), count(lab, "journal")
    result = replay.verify(lab.conn, played.run_ids[0])
    assert result["ok"] and result["checkpoints"]["of"] == result["prompts"]["of"] >= 5
    assert (count(lab, "model_call"), count(lab, "journal")) == (calls, entries)


def test_replay_notices_a_changed_past(lab, played):
    run_id = played.run_ids[0]
    lab.conn.execute("BEGIN")
    try:
        lab.conn.execute("DELETE FROM journal WHERE run_id = ? AND kind = 'tool' AND step = 2", (run_id,))
        assert not replay.verify(lab.conn, run_id)["ok"]
    finally:
        lab.conn.execute("ROLLBACK")


def follow(lab, run):
    from lab.lessons.play import Play

    game = Play(lab.supervisor, base.Lesson(0, "fork", "", (), ()), run.session_id, [run.id])
    game.until_rest()
    return game


def test_a_fork_runs_again_in_a_world_of_its_own(lab, played):
    before = played.world()
    fork = replay.fork(lab.conn, played.run_ids[0], 3)
    game = follow(lab, fork)
    assert list(game.states().values()) == ["done"]
    assert sorted(p["reference"] for p in game.world()["payment"]) == ["INV-701", "INV-702"]
    assert played.world() == before
    assert replay.verify(lab.conn, fork.id)["ok"]


def test_a_fork_without_the_task_ends_differently(lab, played):
    game = follow(lab, replay.fork(lab.conn, played.run_ids[0], 3, drop_block={"layer": "task"}))
    assert not game.world()["payment"], "the block was the reason"


def test_a_fork_with_other_words_does_other_things(lab, played):
    words = 'TASK: Mail accounts@dockside.example that "We close on Friday".'
    game = follow(lab, replay.fork(lab.conn, played.run_ids[0], 1, edit={"layer": "task", "text": words}))
    world = game.world()
    assert not world["payment"] and world["outbox"][0]["body"] == "We close on Friday"


def test_a_fork_needs_a_step_that_was_there(lab, played):
    with pytest.raises(ValueError):
        replay.fork(lab.conn, played.run_ids[0], 99)


def test_an_old_copy_is_brought_up_to_date_by_the_journal(lab, played):
    run = runs.get(lab.conn, played.run_ids[0])
    whole = volume.read(run.id, "ledger.csv")
    assert whole and whole.count("INV-") == 2
    volume.lose(lab.conn, run.session_id, run.id)
    report = volume.wake(lab.conn, run.session_id, run.id, run.step)
    assert report["winner"] == "journal" and report["copy_has_seen"] < report["journal_is_at"]
    assert volume.read(run.id, "ledger.csv") == whole


def test_no_way_out_of_the_volume(lab, played):
    with pytest.raises(ValueError):
        volume.read(played.run_ids[0], "../../lab.db")
