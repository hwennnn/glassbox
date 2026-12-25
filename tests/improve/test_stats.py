import random

import pytest

from lab.improve.stats import Z, as_strangers, fewest_wins, paired_interval, sign_test


@pytest.mark.parametrize(
    ("fixed", "broken", "p"),
    [
        (0, 0, 1.0),
        (1, 1, 1.0),
        (3, 0, 0.25),  # 70% to 80% on 30 cases: it looks good and proves nothing
        (5, 0, 0.0625),
        (6, 0, 0.03125),
        (8, 0, 0.0078125),
        (9, 1, 22 / 1024),  # by hand: 2 * (C(10,0) + C(10,1)) / 2^10
        (1, 9, 22 / 1024),
        (12, 2, 212 / 16384),  # 2 * (1 + 14 + 91) / 2^14
        (21, 9, 0.0427739),  # 2 * P(X <= 9), X ~ Bin(30, 1/2)
    ],
)
def test_sign_test_against_known_values(fixed, broken, p):
    assert sign_test(fixed, broken) == pytest.approx(p, abs=1e-6)


def test_the_least_that_can_be_enough():
    assert fewest_wins(0) == 6 and fewest_wins(1) == 8


def test_interval_with_no_differing_case_has_its_closed_form():
    # With fixed = broken = 0 the score equation can be solved on paper: +- z^2 / (n + z^2).
    low, high = paired_interval(0, 0, 24)
    assert high == pytest.approx(Z**2 / (24 + Z**2)) and low == pytest.approx(-high)


def test_interval_against_two_published_programs():
    # 46 pairs, 15 one way and 6 the other. The R packages ratesci and contingencytables both give
    # 0.000419 to 0.377185 for Tango's interval (psiaims.github.io/CAMIS/R/ci_for_paired_prop.html).
    assert paired_interval(15, 6, 46) == (pytest.approx(0.000419, abs=1e-5), pytest.approx(0.377185, abs=1e-5))
    # The interval leaves out zero by a hair and the exact test says 0.078: the gate asks for both.
    assert sign_test(15, 6) == pytest.approx(0.0784, abs=1e-4)


def test_interval_mirrors_when_old_and_new_swap():
    low, high = paired_interval(7, 2, 30)
    assert paired_interval(2, 7, 30) == (pytest.approx(-high), pytest.approx(-low))


def test_interval_covers_the_truth_about_95_times_in_100():
    dice = random.Random(7)
    n, p_fixed, p_broken = 40, 0.25, 0.10
    covered = 0
    for _ in range(2000):
        rolls = [dice.random() for _ in range(n)]
        fixed = sum(roll < p_fixed for roll in rolls)
        broken = sum(p_fixed <= roll < p_fixed + p_broken for roll in rolls)
        low, high = paired_interval(fixed, broken, n)
        covered += low <= p_fixed - p_broken <= high
    assert 0.93 <= covered / 2000 <= 0.97


def test_a_useless_change_passes_the_test_less_than_5_times_in_100():
    dice = random.Random(3)
    wrong = 0
    for _ in range(4000):
        differing = [dice.random() < 0.5 for _ in range(12)]
        wrong += sign_test(sum(differing), 12 - sum(differing)) < 0.05
    assert wrong / 4000 < 0.05


def test_fishers_test_against_known_values():
    # The lady tasting tea: 3 of 4 cups right. Two-sided 0.4857, in every textbook.
    assert as_strangers(3, 1, 4) == pytest.approx(34 / 70)
    assert as_strangers(5, 5, 10) == pytest.approx(1.0) and as_strangers(0, 0, 4) == 1.0
    # 26 of 40 against 32 of 40: nothing to see. The same cases in pairs, 6 fixed and none broken: p = 0.03.
    assert as_strangers(26, 32, 40) > 0.2 and sign_test(6, 0) < 0.05
