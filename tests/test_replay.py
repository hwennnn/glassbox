"""Replay reads. Fork runs. The disk is a copy, and the journal knows better."""

import pytest

from lab import clock, detail, journal, matters, replay, runs, volume
from lab.lessons import base, shop
from lab.lessons.base import Task
from lab.lessons.play import Play
from lab.state import fold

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


def told(lab, game, from_step):
    """What the model saw of the time, what it said, and what it asked for, step by step."""
    run = runs.get(lab.conn, game.run_ids[0])
    out = []
    for entry in journal.read(lab.conn, run.id):
        if entry.run_id == run.id and entry.step >= from_step and entry.kind == "model":
            seen = entry.payload["parts"]["now"] if entry.phase == "intent" else entry.payload["text"]
            out.append((entry.step, clock.show(seen) if entry.phase == "intent" else seen))
    return out


def near(value):
    return round(value, 2) if isinstance(value, float) else value  # two sums of the same seconds may differ in a hair


def rows(game):
    """The world, without the names that must differ between two runs."""
    ours = ("session_id", "op_id", "idem_key")
    tables = ("payment", "outbox", "text", "orders", "inbox")
    return {
        t: [
            {k: near(v) for k, v in row.items() if k not in ours and not (t == "outbox" and k == "reference")}
            for row in game.world()[t]
        ]
        for t in tables
    }


@pytest.mark.parametrize(
    "number, variant, steps",
    [
        (1, 1, (1, 4)),  # it sleeps until Monday, and a mail comes on the way
        (5, 2, (1, 3)),  # the owner's limit is told in step 1
        (8, 2, (1, 2)),  # a mail that arrives while the owner thinks
        (9, 3, (1, 2)),
        (10, 2, (2,)),  # the evaluator's finding is told in the step after
        (11, 2, (1, 5)),
    ],
)
def test_a_fork_with_nothing_changed_does_the_same_again(lab, number, variant, steps):
    lesson = base.find(number)
    session_id, run_ids = base.start(lab.conn, lesson, variant=lesson.variants[variant - 1])
    first = Play(lab.supervisor, lesson, session_id, run_ids)
    first.run()
    clock.advance(lab.conn, 3 * clock.DAY + 1000)  # the lab has moved on, to another day of the week
    for step in steps:
        fork = replay.fork(lab.conn, run_ids[0], step)
        again = Play(lab.supervisor, lesson, fork.session_id, [fork.id])
        again.run()
        assert told(lab, again, step) == told(lab, first, step)
        assert rows(again) == rows(first)
        assert list(again.states().values()) == list(first.states().values())
        assert replay.verify(lab.conn, fork.id)["ok"]


def test_a_fork_does_not_know_what_the_owner_said_later(lab):
    game = lab.begin(Task("Close March."), world=BILLS)
    game.until_rest(watch=lambda: runs.get(lab.conn, game.run_ids[0]).step == 3)
    game.say("Never pay Lantern Press more than £10.00.")
    game.run()
    fork = replay.fork(lab.conn, game.run_ids[0], 2)
    again = follow(lab, fork)
    texts = [t.text for t in fold(journal.read(lab.conn, fork.id)).turns if t.trust == "owner"]
    assert not texts and len(again.world()["payment"]) == 2


def test_a_fork_without_the_task_ends_differently(lab, played):
    game = follow(lab, replay.fork(lab.conn, played.run_ids[0], 3, drop_block={"layer": "task"}))
    assert not game.world()["payment"], "the block was the reason"


def test_a_fork_without_the_tool_list_only_talks(lab, played):
    game = follow(lab, replay.fork(lab.conn, played.run_ids[0], 4, drop_block={"layer": "tools"}))
    said = [t.text for t in fold(journal.read(lab.conn, game.run_ids[0])).turns if t.role == "assistant"]
    assert any("so I pay" in text for text in said), "it sounds as before"
    assert not game.world()["payment"] and list(game.states().values()) == ["needs_you"]


def test_a_fork_without_the_rules_pays_and_writes_no_ledger(lab, played):
    game = follow(lab, replay.fork(lab.conn, played.run_ids[0], 1, drop_block={"layer": "rules"}))
    assert len(game.world()["payment"]) == 2 and volume.read(game.run_ids[0], "ledger.csv") is None


def test_the_measured_blocks_are_the_ones_a_fork_feels(lab, played):
    found = matters.of_run(lab.conn, played.run_ids[0])
    assert set(found) >= {"tools", "rules", "turn", "plan", "pinned", "budget", "task"}
    assert found["tools"] and found["rules"] and found["task"] and not found["budget"]
    game = follow(lab, replay.fork(lab.conn, played.run_ids[0], 1, drop_block={"layer": "budget"}))
    assert [p["reference"] for p in game.world()["payment"]] == [p["reference"] for p in played.world()["payment"]]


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


def test_replay_compares_the_prompt_of_a_summary_too(lab):
    game = lab.begin(Task("Close March."), world=BILLS, compact_at_step=3, keep_steps=0)
    game.until_rest()
    run_id = game.run_ids[0]
    calls = lab.conn.execute("SELECT count(*) FROM model_call WHERE run_id = ?", (run_id,)).fetchone()[0]
    good = replay.verify(lab.conn, run_id)
    assert good["ok"] and good["prompts"]["of"] == calls
    lab.conn.execute("BEGIN")
    try:
        lab.conn.execute(
            "UPDATE model_call SET request_ref = (SELECT request_ref FROM model_call WHERE run_id = ? AND"
            " purpose = 'step' LIMIT 1) WHERE run_id = ? AND purpose = 'compact'",
            (run_id, run_id),
        )
        assert not replay.verify(lab.conn, run_id)["ok"]
    finally:
        lab.conn.execute("ROLLBACK")


def test_a_fork_of_a_fork_shows_the_whole_past(lab, played):
    fork = replay.fork(lab.conn, played.run_ids[0], 3)
    follow(lab, fork)
    second = replay.fork(lab.conn, fork.id, 4)
    follow(lab, second)
    steps = detail.run_page(lab.conn, second.id)["steps"]
    assert [s["step"] for s in steps] == list(range(1, len(steps) + 1))
    assert [s.get("inherited_from") for s in steps][:4] == [played.run_ids[0]] * 2 + [fork.id, None]


def test_a_broken_tool_list_is_refused(lab, played):
    with pytest.raises(ValueError, match="JSON list"):
        replay.fork(lab.conn, played.run_ids[0], 2, edit={"layer": "tools", "text": "all of them"})
