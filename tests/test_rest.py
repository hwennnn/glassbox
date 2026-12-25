"""Going to rest. The owner may answer, write or cancel while the worker is still finishing the step, and
finds the run "running". Then nobody wakes it later, so the worker must look once more as it lets go."""

import pytest

from lab import leases, runs
from lab.lessons import shop
from lab.lessons.base import Task
from lab.loop import Stop, Worker
from lab.policy import approvals

COUNTS = {"idle_steps": 0, "nudges": 0, "repairs": 0}
ASKS_FIRST = shop.pay_goal(801, "Lantern Press", "640.00")


def test_a_yes_that_comes_before_the_run_has_stopped_is_enough(lab):
    game = lab.begin(Task(ASKS_FIRST), pace_ms=120)
    game.until_rest(watch=lambda: bool(game.open_questions()))
    assert list(game.states().values()) == ["running"], "the card is on the screen and the worker still works"
    assert game.decide_all()
    game.until_rest()
    assert list(game.states().values()) == ["done"]
    assert [p["reference"] for p in game.world()["payment"]] == ["INV-801"]


@pytest.fixture
def worker(conn):
    """A worker in this process, at the moment where its step is over."""
    session = runs.create_session(conn)
    run = runs.create(conn, session.id, "close the month")
    return Worker(conn, leases.claim(conn, run.id, "w-1", 60))


def rest(worker, state):
    if state == "parked":
        with pytest.raises(Stop):
            worker._park({"mail_from": "a@b.example", "hours": 5, "reason": "x"}, COUNTS)
    else:
        with pytest.raises(Stop):
            worker.next_step(state, COUNTS, "Waiting for a person")
    return runs.get(worker.conn, worker.run.id)


def cancel(worker):
    worker.conn.execute("UPDATE run SET cancel_requested = 1 WHERE id = ?", (worker.run.id,))


def test_without_news_it_rests(worker):
    worker._ask("May I?")
    assert rest(worker, "needs_you").state == "needs_you"


def test_words_of_the_owner_keep_it_from_going_to_sleep(worker):
    approvals.tell(worker.conn, worker.run.id, "owner", "OWNER: stop waiting, call them.", "owner")
    run = rest(worker, "parked")
    assert (run.state, run.wake_at) == ("ready", None)
    assert worker.conn.execute("SELECT count(*) FROM wait WHERE state = 'open'").fetchone()[0] == 0


@pytest.mark.parametrize("state", ["parked", "needs_you"])
def test_a_cancel_is_not_left_lying(worker, state):
    worker._ask("May I?")
    cancel(worker)
    assert rest(worker, state).state == "ready"


def test_a_cancel_also_counts_when_it_stops_inside_a_step(worker):
    cancel(worker)
    with pytest.raises(Stop):
        worker.park_mid_step("the model does not answer")
    assert runs.get(worker.conn, worker.run.id).state == "ready"


def test_an_answer_counts_when_it_stops_inside_a_step(worker):
    with pytest.raises(Stop):
        worker.hand_over("Did it arrive?")  # asked, and already answered
    assert runs.get(worker.conn, worker.run.id).state == "ready"


def test_the_owners_last_words_are_heard_before_the_run_is_done(worker):
    approvals.tell(worker.conn, worker.run.id, "owner", "OWNER: one more thing.", "owner")
    worker.next_step("done", COUNTS, "Done")
    assert runs.get(worker.conn, worker.run.id).state == "running"


def test_a_cancelled_run_leaves_no_open_question(worker):
    worker._ask("May I?")
    with pytest.raises(Stop):
        worker._cancel()
    assert [a["state"] for a in approvals.for_run(worker.conn, worker.run.id)] == ["expired"]


def test_a_worker_that_dies_while_it_cancels_does_not_take_the_wish_with_it(lab):
    goal = " ".join(shop.pay_goal(310 + i, "Dockside Paper", "10.00") for i in range(3))
    dies_twice = [
        ("after_intent", {"tool": "bank_pay"}, 1),
        ("service_committed_no_reply", {"service": "bank"}, 1),  # this one while the cancel settles the first
    ]
    game = lab.begin(Task(goal), faults=dies_twice)
    game.until_rest(watch=lambda: bool(lab.seen(game, "fault.kill")))
    lab.conn.execute("UPDATE run SET cancel_requested = 1 WHERE id = ?", (game.run_ids[0],))
    game.until_rest()
    assert len(lab.seen(game, "fault.kill")) == 2
    assert list(game.states().values()) == ["cancelled"]
    assert len(game.world()["payment"]) == 1, "what was under way is settled, and nothing new is started"
