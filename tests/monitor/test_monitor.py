"""The monitor says a number, and Explore shows the steps behind it. Both must be the same. An alert fires on what
really happened, once, and goes when it has passed."""

import time
from collections.abc import Iterator

import pytest

from lab import clock, runs
from lab.lessons import shop
from lab.lessons.base import Task
from lab.monitor import alerts, numbers, stepped
from lab.policy import approvals
from lab.traces import explore, sql, table
from tests.conftest import Lab
from tests.many import play_into

CHOSEN = ((2, 2), (3, 1), (5, 2), (9, 3), (11, 2))


@pytest.fixture(scope="module")
def played(lab: Lab) -> Iterator[dict]:
    yield play_into(lab.supervisor, *CHOSEN)


@pytest.fixture(autouse=True)
def normal_rules(lab: Lab) -> None:
    lab.conn.execute("DELETE FROM alert_rule")
    lab.conn.execute("DELETE FROM alert")
    lab.conn.execute("DELETE FROM setting WHERE key = 'alerts_upto'")
    table.catch_up(lab.conn)


def of(lab: Lab, rule: str) -> list[dict]:
    alerts.look(lab.conn)
    return [a for a in alerts.listed(lab.conn) if a["rule"] == rule]


@pytest.mark.parametrize("which", ["sim", "real"])
def test_a_bar_and_the_steps_it_opens_are_the_same(lab, played, which):
    page = numbers.monitor(lab.conn, {"clock": which})
    bars = page["chart"]["bars"]
    # A step that began in one bar and was taken over in a later one is in both.
    assert sum(bar["sums"]["steps"] for bar in bars) >= page["total"]["steps"] > 20
    for bar in bars:
        behind = explore.explore(lab.conn, bar["filter"])["total"]
        assert behind["whole_steps"] == bar["sums"]["steps"] and behind["whole_bad"] == bar["sums"]["wrong"]
        assert behind["cost"] == pytest.approx(bar["sums"]["cost"], abs=1e-5)


def test_a_step_that_two_workers_had_is_one_step(lab, played):
    total = numbers.monitor(lab.conn, {})["total"]
    real = lab.conn.execute("SELECT count(*) AS n FROM (SELECT DISTINCT run_id, step FROM model_call)").fetchone()["n"]
    rows = explore.explore(lab.conn, {})["total"]["steps"]
    assert real <= total["steps"] < rows, "somebody was killed in these runs"
    assert 0 < total["taken_over"] <= rows - total["steps"]
    alerts.change(lab.conn, "errors", 0)
    for alert in of(lab, "errors"):
        numbered = {r["step"] for r in explore.explore(lab.conn, {"run": alert["run_id"], "limit": "500"})["rows"]}
        assert f"of {len(numbered)} steps" in alert["words"]


def test_a_double_payment_fires_and_one_payment_does_not(lab, played):
    twice = {
        game.session_id
        for game in played.values()
        if len({(p["reference"], p["amount"]) for p in game.world()["payment"]}) < len(game.world()["payment"])
    }
    if not twice:
        twice = {play_into(lab.supervisor, (3, 2))[3, 2].session_id}
        table.catch_up(lab.conn)
    found = of(lab, "twice")
    assert {a["session_id"] for a in found} == twice
    with pytest.raises(ValueError):
        alerts.change(lab.conn, "twice", on=False)
    assert all(a["state"] == "fired" and "was paid 2 times" in a["words"] for a in found)


def test_a_run_with_no_money_left_is_on_top_until_it_is_seen(lab, played):
    game = lab.begin(Task(shop.pay_goal(831, "Dockside Paper", "1.00"), budget_limit=0.004))
    game.until_rest()
    [run_id] = game.run_ids
    assert runs.get(lab.conn, run_id).state == "failed"
    [alert] = [a for a in of(lab, "money") if a["run_id"] == run_id]
    listed = numbers.run_list(lab.conn)
    assert run_id in [r["run_id"] for r in listed["runs"][: listed["need"]] if r["state"] == "broke"]
    assert alerts.need(lab.conn) == listed["need"]
    alerts.seen(lab.conn, str(alert["id"]))
    listed = numbers.run_list(lab.conn)
    assert run_id not in [r["run_id"] for r in listed["runs"][: listed["need"]]]


def test_a_run_refused_for_the_money_of_another_is_told_so(lab, played):
    game = play_into(lab.supervisor, (12, 2))[12, 2]
    told = [a for a in of(lab, "money") if a["run_id"] in game.run_ids]
    assert told and all("set aside for another run" in a["words"] for a in told)
    assert all("Wait until the other run ends" in a["do"] and "A loop" not in a["do"] for a in told)


def test_a_paused_run_with_a_dead_worker_needs_somebody(lab, played):
    game = lab.begin(Task(shop.pay_goal(821, "Dockside Paper", "1.00")), pace_ms=80)
    [run_id] = game.run_ids
    game.until_rest(watch=lambda: runs.get(lab.conn, run_id).state == "running")
    before = numbers.run_list(lab.conn)["need"]
    lab.conn.execute("UPDATE run SET pause_mode = 'paused' WHERE id = ?", (run_id,))
    assert numbers.run_list(lab.conn)["need"] == before, "paused with a living worker is only paused"
    lab.supervisor.signal_worker(run_id, "kill")
    deadline = time.monotonic() + 10
    while numbers.workers(lab.conn) and time.monotonic() < deadline:
        lab.supervisor.tick()
    listed = numbers.run_list(lab.conn)
    assert listed["need"] == alerts.need(lab.conn) == before + 1
    assert run_id in {r["run_id"] for r in listed["runs"][: listed["need"]] if r["state"] == "abandoned"}
    lab.conn.execute("UPDATE run SET pause_mode = 'play' WHERE id = ?", (run_id,))
    game.until_rest()
    assert numbers.run_list(lab.conn)["need"] == before


def test_a_protection_is_counted_by_the_steps_that_explore_shows(lab, played):
    counted = {row["guard"]: row["n"] for row in numbers.monitor(lab.conn, {})["guards"]}
    assert {"permission_gate", "journal", "stuck_detection"} <= set(counted) <= set(stepped.STEPPED_IN)
    for guard, n in counted.items():
        assert explore.explore(lab.conn, {"guard": guard})["total"]["steps"] == n


def test_a_short_time_shows_less_and_an_unknown_clock_is_refused(lab, played):
    assert numbers.monitor(lab.conn, {"clock": "real", "seconds": "0.001"})["total"]["steps"] == 0
    with pytest.raises(ValueError):
        numbers.monitor(lab.conn, {"clock": "moon"})


def test_a_percentile_is_a_value_that_was_measured():
    assert numbers.part([1, 2, 3, 4], 0.5) == 2 and numbers.part([1, 2, 3, 4], 0.95) == 4
    assert numbers.part([7], 0.5) == 7 and numbers.part([], 0.5) is None


def test_the_cost_alert_names_the_step_that_went_over_and_follows_the_number(lab, played):
    alerts.change(lab.conn, "cost", 0.01)
    found = of(lab, "cost")
    assert found
    for alert in found:
        calls = lab.conn.execute("SELECT step, cost FROM model_call WHERE run_id = ?", (alert["run_id"],)).fetchall()
        before = sum(c["cost"] or 0 for c in calls if c["step"] < alert["step"])
        assert before <= 0.01 < before + sum(c["cost"] or 0 for c in calls if c["step"] == alert["step"])
    assert len(of(lab, "cost")) == len(found), "a second look fires nothing twice"
    alerts.change(lab.conn, "cost", 100)
    assert {a["state"] for a in of(lab, "cost")} == {"over"}
    alerts.change(lab.conn, "cost", 0.01)
    assert {a["state"] for a in of(lab, "cost")} == {"fired"}, "back under the old number it rings again"


def test_a_bill_is_over_when_its_run_has_ended_and_somebody_has_seen_it(lab, played):
    alerts.change(lab.conn, "cost", 0.001)
    ended = [a for a in of(lab, "cost") if runs.get(lab.conn, a["run_id"]).state in runs.FINAL]
    assert ended and ended[0]["state"] == "fired"
    alerts.seen(lab.conn, str(ended[0]["id"]))
    assert next(a for a in of(lab, "cost") if a["id"] == ended[0]["id"])["state"] == "over"


def test_a_loop_and_a_full_context_are_noticed(lab, played):
    stuck = of(lab, "stuck")
    assert played[11, 2].run_ids[0] in {a["run_id"] for a in stuck}
    alerts.change(lab.conn, "context", 40)
    for alert in of(lab, "context"):
        assert alert["value"] > 40 and alert["step"] > 1
    assert of(lab, "context")


def test_a_rule_that_is_off_says_nothing_and_a_wild_number_is_refused(lab, played):
    alerts.change(lab.conn, "stuck", on=False)
    assert not of(lab, "stuck")
    with pytest.raises(ValueError):
        alerts.change(lab.conn, "context", 900)


def test_the_two_questions_about_trouble_find_it(lab, played):
    asked = {q["title"]: sql.ask(lab.conn, q["sql"])["rows"] for q in sql.QUESTIONS[:3]}
    session = {s for s, *_ in asked["Was anything paid twice?"]}
    twice = lab.conn.execute("SELECT 1").fetchone() and {
        game.session_id
        for game in played.values()
        if len({p["reference"] for p in game.world()["payment"]}) < len(game.world()["payment"])
    }
    assert session == twice
    assert played[11, 2].run_ids[0] in {row[0] for row in asked["Which run was stuck, and is it still?"]}


def test_a_question_waits_first_in_the_list_until_it_is_answered(lab, played):
    game = lab.begin(Task(shop.pay_goal(801, "Lantern Press", "640.00"), [shop.paid(801, 64_000)]))
    game.until_rest()
    [run_id] = game.run_ids
    listed = numbers.run_list(lab.conn)
    waiting = [r["run_id"] for r in listed["runs"][: listed["need"]]]
    assert run_id in waiting and alerts.need(lab.conn) == listed["need"]
    assert "£640.00" in listed["runs"][waiting.index(run_id)]["why"]
    assert run_id not in {a["run_id"] for a in of(lab, "approval")}, "two minutes have not passed"
    alerts.change(lab.conn, "approval", 0)
    assert next(a for a in of(lab, "approval") if a["run_id"] == run_id)["state"] == "fired"
    [question] = [a for a in approvals.for_run(lab.conn, run_id) if a["state"] == "open"]
    approvals.decide(lab.conn, question["id"], "approve", question["args_hash"])
    assert next(a for a in of(lab, "approval") if a["run_id"] == run_id)["state"] == "over"
    game.until_rest()


def test_a_frozen_worker_is_silent_until_it_beats_again(lab, played):
    game = lab.begin(Task(shop.pay_goal(811, "Dockside Paper", "1.00")), pace_ms=60)
    alerts.change(lab.conn, "silent", 1)

    def works() -> bool:
        return any(w["quiet"] is not None for w in numbers.workers(lab.conn))

    game.until_rest(watch=works)
    assert works()
    lab.supervisor.signal_worker(game.run_ids[0], "freeze")
    time.sleep(1.2)
    assert [a["state"] for a in of(lab, "silent")] == ["fired"]
    lab.conn.execute("UPDATE run SET state = 'done' WHERE id = ?", (game.run_ids[0],))
    assert [a["state"] for a in of(lab, "silent")] == ["over"], "its run is done, so nothing waits for this worker"
    lab.conn.execute("UPDATE run SET state = 'running' WHERE id = ?", (game.run_ids[0],))
    assert [a["state"] for a in of(lab, "silent")] == ["fired"]
    game.thaw()
    time.sleep(0.3)
    assert [a["state"] for a in of(lab, "silent")] == ["over"]
    game.until_rest()
    assert clock.now(lab.conn) >= clock.START
