"""The shelf, the choice and the trial of a skill, without processes."""

import pytest

from lab.skills import shelf, sim_rules, trial
from lab.skills.shelf import Skill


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
