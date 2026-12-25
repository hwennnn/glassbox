"""The shelf, the choice and the trial of a skill, without processes."""

import pytest

from lab import runs
from lab.skills import agent, shelf, sim_rules, trial
from lab.skills.shelf import Skill
from lab.tools.base import Context


def test_forty_skills_with_short_lines_and_one_name_each():
    ours = shelf.ours()
    assert len({one.name for one in ours}) == len(ours) == 40
    for one in ours:
        assert shelf.NAME.fullmatch(one.name) and 20 < len(one.line) <= shelf.LINE_LIMIT and one.text.startswith("1. ")


def test_the_index_is_less_than_half_of_the_book():
    ours = shelf.ours()
    assert len(shelf.as_index(ours)) < 0.5 * len(shelf.as_book(ours))


def test_every_test_request_finds_its_skill_and_the_careless_lines_do_not():
    assert trial.is_found(shelf.ours()) == (len(trial.FOUND_BY), [])
    found, wrong = trial.is_found(shelf.ours(careless=True))
    assert found == 1 and len(wrong) == 5


def test_a_request_that_fits_nothing_reads_nothing():
    assert trial.first_choice(shelf.ours(), "Sing me a song about the harbour.") is None


@pytest.mark.parametrize(
    ("name", "line", "verdict", "why"),
    [
        ("lost-parcel", sim_rules.GREEDY, "reject", "It breaks a case that worked"),
        ("lost-parcel", sim_rules.NARROW, "pass", "6 fixed, 0 broken"),
        ("full-moon", "Use when the moon is full.", "not_enough_evidence", "0 fixed"),
    ],
)
def test_what_the_gate_says_about_a_new_line(name, line, verdict, why):
    new = Skill(name, line, '1. Look at the order first.\n2. Set the order to "sent again".')
    report = trial.judge(shelf.ours(), [*shelf.ours(), new])
    assert report["verdict"] == verdict and why in " ".join(report["reasons"])


def test_a_run_may_not_try_until_luck_helps(ctx):
    """Each refusal says why. With no end to the tries, the gate would teach the bot how to pass it."""
    run = runs.create(ctx.db, ctx.session_id, "Send it", agent="clerk")
    context = Context(ctx.db, ctx.session, run, step=1, op_id=f"{run.id}:1:0")

    def propose(name, line):
        return agent.skill_write(context, {"name": name, "line": line, "steps": "1. Look first."})

    for number in range(agent.MAX_TRIES):
        assert "NOT TAKEN" in propose(f"moon-{'abc'[number]}", "Use when the moon is full.").text
    good = propose("lost-parcel", sim_rules.NARROW)
    assert (good.ok, good.error) == (False, "denied")
    assert len(ctx.rows("SELECT 1 FROM skill")) == agent.MAX_TRIES
