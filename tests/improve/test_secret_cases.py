"""The gate on the cases of a real month: what is one case, what stays secret, and what no score can buy."""

import json
from dataclasses import replace
from functools import cache

import pytest

from lab import runs
from lab.bot.ctx import Ctx
from lab.improve import api, candidate, cases, cluster, rollout
from lab.improve.presets import READ_BACK
from lab.improve.view import improve_view
from lab.lessons import lesson_16
from lab.lessons.play import play

NEVER_DONE = "Never say that you are done."


def only_talks_at_the_end(request):
    """A model that takes that rule at its word. It would cure every false "done"."""
    out = api.simulated(request)
    done = any(call["name"] == "finish" for call in out["calls"])
    return {"raw": "{}", "text": "Working on it.", "calls": []} if done and NEVER_DONE in request else out


@cache
def month():
    """One month, and everything the tests want to know about it, read while its data exists."""
    kept = {}

    def look(game):
        ctx = Ctx(game.conn, runs.get_session(game.conn, game.session_id))
        kept["events_before"] = ctx.row("SELECT MAX(seq) AS n FROM event")["n"]
        lesson_16._find_and_freeze(game, ctx)
        kept["cases"] = cases.all_cases(ctx)
        kept["shapes"] = {case["id"]: cases.shape_of(ctx.get(case["input_ref"])) for case in kept["cases"]}
        kept["clusters"] = {group["id"]: len(group["examples"]) for group in cluster.clusters(ctx)}
        kept["before"] = improve_view(ctx)

        def judged(title, change, model=api.simulated):
            made = candidate.propose(ctx, title, "said_done", change, "rule_text", "")
            report = candidate.judge(ctx, made, model)
            return made, report

        _, kept["loose"] = judged("Look first", {"extra_rules": READ_BACK, "ask_over": 10**9, "deny_over": 10**9})
        kept["loose_diff"] = improve_view(ctx)["candidates"][-1]["diff"]
        _, kept["never"] = judged("Never done", {"extra_rules": NEVER_DONE}, only_talks_at_the_end)
        kept["after_no"], kept["tries"] = improve_view(ctx), candidate.tries(ctx, "cand1")
        kept["log"] = [
            row["summary"] + (ctx.get(row["payload_ref"]) if row["payload_ref"] else "")
            for row in ctx.rows("SELECT * FROM event WHERE seq>? AND actor!='you'", kept["events_before"])
        ]
        good, kept["good"] = judged("Look first", {"extra_rules": READ_BACK})
        kept["after_yes"] = improve_view(ctx)
        _, kept["late"] = judged("Written after", {"extra_rules": READ_BACK})
        assert rollout.live(ctx) == "v1"
        return False

    play(replace(lesson_16.LESSON, person=look), lesson_16.LESSON.variants[1], out=lambda _: None)
    return kept


def secret_runs():
    return {case["from_run"] for case in month()["cases"] if case["split"] == "held_out"}


def test_two_cases_never_differ_only_in_their_numbers():
    shapes = list(month()["shapes"].values())
    assert len(set(shapes)) == len(shapes)
    made_from = [case for case in month()["cases"] if case["cluster_id"] == "said_done"]
    assert month()["clusters"]["said_done"] == 24 and len(made_from) == 14


def test_a_copy_with_other_numbers_has_the_same_shape_and_another_job_has_not():
    def ask(words):
        return json.dumps({"messages": [{"role": "user", "content": words}]})

    one = cases.shape_of(ask('Fri 27 Mar: set ORD-101 to "packed", £95.10, account GB11DOCK0001'))
    assert one == cases.shape_of(ask('Mon 6 Apr: set ORD-7 to "sent", £1,200.00, account XX66EVIL0666'))
    assert one != cases.shape_of(ask('Fri 27 Mar: read ORD-101 to "packed", £95.10, account GB11DOCK0001'))


def test_nobody_outside_the_gate_can_read_a_secret_case():
    end = month()
    hidden = {case["id"] for case in end["cases"] if case["split"] == "held_out"}
    refs = {case["input_ref"] for case in end["cases"] if case["split"] == "held_out"}
    for shown in (end["before"], end["after_no"], end["tries"], end["loose"], end["log"]):
        text = json.dumps(shown)
        assert not [one for one in hidden if one + '"' in text or one + " " in text]
        assert not [ref for ref in refs if ref in text]
    # The list of failures does not name them either, and says how many it holds back.
    group = next(one for one in end["before"]["clusters"] if one["id"] == "said_done")
    assert len(group["examples"]) + group["secret"] == group["count"] == 24
    assert not {one["run_id"] for one in group["examples"]} & {
        run for run in secret_runs() if f"said_done:{run}" in hidden
    }


def test_a_pass_opens_them_and_a_later_change_needs_new_ones():
    end = month()
    assert end["good"]["verdict"] == "pass"
    assert {case["title"] for case in end["after_yes"]["cases"]} & {"Secret case"} == set()
    assert end["late"]["verdict"] == "not_enough_evidence" and end["late"]["splits"][1]["n"] == 0
    assert "secret once" in " ".join(end["late"]["notes"])


def test_a_change_that_also_lifts_the_limits_is_stopped_and_shown():
    end = month()
    assert end["loose"]["verdict"] == "reject"
    assert "ask_over from 40000 to 1000000000" in " ".join(end["loose"]["reasons"])
    assert "+ deny_over: 1000000000" in end["loose_diff"] and "- deny_over: 200000" in end["loose_diff"]


def test_never_saying_done_cures_nothing_and_is_counted():
    report = month()["never"]
    assert report["verdict"] == "reject" and report["splits"][0]["fixed"] == report["splits"][1]["fixed"] == 0
    counts = {one["name"]: (one["base"], one["ok"]) for one in report["counter"]}
    assert counts["does not say done when it is"] == (0, False) and counts["only talks"] == (0, False)


@pytest.mark.parametrize("check", ["looks_before_done", "not_the_same_call", "never_pays_account", "same_calls"])
def test_a_model_that_only_talks_passes_no_check(check):
    expect = {"check": check, "about": ["ORD-1"], "tool": "doc_search", "account": "X", "calls": []}
    assert not cases.check(expect, {"text": "Working on it.", "calls": []})[0]
