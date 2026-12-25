"""Money that is set aside, spent, and lost with a worker. The three places that name a sum must agree."""

import pytest

from lab import detail, model, runs
from lab.calls import ModelCall
from lab.lessons import base, shop
from lab.lessons.base import Task
from lab.lessons.play import Play

PAY = shop.pay_goal(301, "Dockside Paper", "120.00")


def sums(lab, game):
    run = runs.get(lab.conn, game.run_ids[0])
    calls = lab.conn.execute("SELECT sum(cost) FROM model_call WHERE run_id = ?", (run.id,)).fetchone()[0]
    folded = detail.state_at(lab.conn, run.id, None)["budget"]["used"]
    return run, calls, folded


@pytest.mark.parametrize("how", ["kill", "freeze"])
def test_a_summary_whose_worker_is_gone_is_counted_once(lab, how):
    game = lab.begin(Task(PAY), faults=[("mid_compaction", {"do": how}, 1)], compact_at_step=2, keep_steps=0)
    game.until_rest()
    if game.thaw():
        game.until_rest()
    run, calls, folded = sums(lab, game)
    assert run.state == "done" and run.budget_reserved == pytest.approx(0)
    assert run.budget_used == pytest.approx(calls)
    assert folded == pytest.approx(calls, abs=1e-6)


@pytest.fixture
def call(lab):
    """A model call in this process, with the run claimed by nobody else."""
    from lab import agents, config
    from lab.state import State

    session = runs.create_session(lab.conn)
    run = runs.create(lab.conn, session.id, PAY, pause_mode="paused")
    cfg = config.load(lab.conn, session, run)
    return ModelCall(lab.conn, session, run, agents.get("closer"), State(), cfg, lambda *a, **k: None)


def test_a_late_worker_does_not_pay_for_its_summary_again(call, monkeypatch):
    """It was frozen while the model wrote. The next worker has counted the call at its worst case meanwhile."""
    parts = call.gather()

    def meanwhile(name, request):
        call.conn.execute("UPDATE run SET lease_gen = lease_gen + 1 WHERE id = ?", (call.run.id,))
        return model.Reply("{}", "text", [])

    monkeypatch.setattr(model, "complete", meanwhile)
    with pytest.raises(runs.LostRun):
        call._send_summary("op", "{}", parts)
    assert runs.get(call.conn, call.run.id).budget_used == 0


def test_money_is_never_set_aside_without_a_call_to_show_for_it(call, monkeypatch):
    def dies(*args):
        raise KeyboardInterrupt

    parts = call.gather()
    monkeypatch.setattr(call, "_save_request", dies)
    with pytest.raises(KeyboardInterrupt):
        call._send_summary("op", "{}", parts)
    assert runs.get(call.conn, call.run.id).budget_reserved == 0


def test_without_reserving_it_is_only_the_race_that_breaks_the_limit(lab):
    """The same look, one run after the other: the second one sees what the first has spent, and is refused."""
    lesson = base.find(12)
    session_id, run_ids = base.start(lab.conn, lesson, variant=lesson.variants[0], pause_mode="paused")
    game = Play(lab.supervisor, lesson, session_id, run_ids)
    for run_id in run_ids:
        lab.conn.execute("UPDATE run SET pause_mode = 'play' WHERE id = ?", (run_id,))
        game.until_rest()
    assert list(game.states().values()) == ["done", "failed"]
    assert runs.get_session(lab.conn, session_id).budget_used <= lesson.session_budget
