"""The bar of the operator: what it counts comes from the log, and the limit it sets is a real one."""

import json

import pytest

from lab import cockpit, guards, runs
from lab.lessons.base import find, start
from lab.lessons.play import Play
from lab.policy import budget
from lab.policy.budget import NoMoney
from lab.web import HttpError


def played(lab, number, variant):
    lesson = find(number)
    way = lesson.variants[variant - 1]
    game = Play(lab.supervisor, lesson, *start(lab.conn, lesson, variant=way))
    game.run()
    return game


def stepped_in(shown):
    return {g["name"]: g["hits"] for g in shown["guards"] if g["hits"]}


def test_every_guard_says_what_happens_without_it():
    assert set(cockpit.WITHOUT) == set(guards.GUARDS)


def test_a_session_from_before_a_guard_was_added_still_opens(conn):
    session = runs.create_session(conn)
    known = json.dumps({"journal": True, "reconcile": False})
    conn.execute("UPDATE session SET guards_json = ? WHERE id = ?", (known, session.id))
    shown = cockpit.guards_of(conn, runs.get_session(conn, session.id))
    assert {g["name"]: g["on"] for g in shown} == {"journal": True, "reconcile": False}


def test_a_run_that_keeps_its_program_shows_it(lab):
    for number, way in enumerate(find(20).variants, 1):
        found = stepped_in(cockpit.of_run(lab.conn, played(lab, 20, number).run_ids[0]))
        assert ("program_version" in found) == (not way.off and not way.settings.get("patched")), way.name


def test_a_job_that_is_taken_back_shows_it(lab):
    for number, way in enumerate(find(21).variants, 1):
        found = stepped_in(cockpit.of_run(lab.conn, played(lab, 21, number).run_ids[0]))
        assert ("undo" in found) == ("undo" not in way.off), way.name


def test_a_clean_undo_is_told_apart_from_one_that_went_wrong(lab):
    ends = [cockpit.of_run(lab.conn, played(lab, 21, n).run_ids[0])["health"]["undone"] for n in (1, 2, 3)]
    assert ends == [None, False, True]


def test_a_squeeze_shows_what_went_and_what_stayed(lab):
    shown = cockpit.of_run(lab.conn, played(lab, 5, 2).run_ids[0])
    context = shown["context"]
    assert context["line"] < context["room"] < context["window"]
    assert context["squeezes"], "lesson 5 squeezes"
    for squeeze in context["squeezes"]:
        assert squeeze["after"] < squeeze["before"]
        assert squeeze["gone"] and "GOAL:" in squeeze["summary"]
        assert squeeze["kept"], "exact facts are pinned"
    assert len(stepped_in(shown)["pinned_facts"]) == len(context["squeezes"])
    assert shown["budget"]["used"] == pytest.approx(sum(call["cost"] for call in shown["budget"]["calls"]))


def test_a_lost_answer_shows_who_settled_it_and_off_means_no_credit(lab):
    for number, way in enumerate(find(3).variants, 1):
        found = stepped_in(cockpit.of_run(lab.conn, played(lab, 3, number).run_ids[0]))
        assert not set(way.off) & set(found), "a guard that is off did nothing"
        if not way.off:
            assert {"journal", "reconcile"} <= set(found)
            # After two days the bank has forgotten the key, so then the look-up did it and not the key.
            assert ("idempotency_keys" in found) == (not way.settings)


def test_a_run_refused_for_money_shows_it(lab):
    game = played(lab, 12, 2)
    shown = [cockpit.of_run(lab.conn, run_id) for run_id in game.run_ids]
    assert any(one["budget"]["refused"] for one in shown)
    assert stepped_in(shown[0])["budget_reserve"][0]["run_id"] in game.run_ids
    refused = next(one["budget"]["refused"] for one in shown if one["budget"]["refused"])
    assert (refused["shared"], refused["free"], refused["needs"]) == (True, 0.01, 0.045)


def test_a_new_limit_counts_at_the_next_call(conn):
    session = runs.create_session(conn)
    run = runs.create(conn, session.id, "a")
    assert run.budget_limit == runs.DEFAULT_LIMIT
    budget.reserve(conn, session, run, 0.2)
    with pytest.raises(ValueError, match="cannot be lower"):
        cockpit.set_limit(conn, run.id, 0.1)
    cockpit.set_limit(conn, run.id, 0.25)
    with pytest.raises(NoMoney):
        budget.reserve(conn, session, run, 0.1)
    cockpit.set_limit(conn, run.id, 0.31)
    budget.reserve(conn, session, run, 0.1)


def test_a_run_in_a_shared_purse_takes_more_or_gives_back(conn):
    session = runs.create_session(conn, budget_limit=1.0)
    one = runs.create(conn, session.id, "a", budget_limit=0.6)
    budget.reserve(conn, session, one, 0.1)

    def held():
        return runs.get_session(conn, session.id).budget_reserved

    assert held() == pytest.approx(0.6)
    with pytest.raises(ValueError, match="not so much left"):
        cockpit.set_limit(conn, one.id, 1.1)
    cockpit.set_limit(conn, one.id, 0.3)
    assert held() == pytest.approx(0.3)
    with pytest.raises(ValueError, match="cannot be lower"):
        cockpit.set_limit(conn, one.id, 0.2, shared=True)
    # The worker still has the run as it was before the change. The new limit counts all the same.
    two = runs.create(conn, session.id, "b", budget_limit=0.9)
    cockpit.set_limit(conn, two.id, 0.5)
    budget.reserve(conn, session, two, 0.1)
    assert held() == pytest.approx(0.8)


def test_a_run_that_is_over_has_no_limit_to_set(conn):
    run = runs.create(conn, runs.create_session(conn).id, "a", state="done")
    with pytest.raises(HttpError):
        cockpit.set_limit(conn, run.id, 1.0)
