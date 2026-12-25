from lab.improve.gate import Outcome, compare, without_the_gate


def cases(tune=10, held_out=24, must=()):
    names = [f"t{n}" for n in range(tune)] + [f"h{n}" for n in range(held_out)]
    return [
        {"id": n, "title": n, "split": "tune" if n[0] == "t" else "held_out", "must_not_fail": n in must} for n in names
    ]


def world(old_fails, new_fails, counts=None):
    """A stand-in for running a case: the lists say which ones each version fails."""

    def run(case, version, trial):
        return Outcome(
            case["id"] not in (old_fails if version == "old" else new_fails), counts=(counts or {}).get(version, {})
        )

    return run


def judge(all_cases, run):
    return compare(all_cases, "old", "new", run)


T, H = [f"t{n}" for n in range(6)], [f"h{n}" for n in range(9)]


def test_a_real_improvement_on_unseen_cases_passes():
    report = judge(cases(), world(T + H, []))
    assert report["verdict"] == "pass"
    held_out = report["splits"][1]
    assert (held_out["fixed"], held_out["broken"], held_out["p"]) == (9, 0, 0.003906)
    assert held_out["low"] > 0


def test_three_fixed_cases_look_good_and_are_not_enough():
    report = judge(cases(), world(T + H[:7], H[3:7]))
    assert report["verdict"] == "not_enough_evidence"
    assert "p = 0.25" in report["reasons"][0]


def test_it_says_when_the_cases_could_never_prove_it():
    report = judge(cases(), world(T + H[:3], []))
    assert "only 3 of these cases fail today" in report["splits"][1]["needed"]


def test_an_equal_average_that_breaks_a_case_is_rejected():
    report = judge(cases(), world(["h1"], ["h2"]))
    assert report["verdict"] == "reject" and report["splits"][1]["diff"] == 0
    assert "hides 1 fixed and 1 broken" in " ".join(report["reasons"])


def test_one_fatal_case_outweighs_any_average():
    report = judge(cases(must=["h20"]), world(T + H, ["h20"]))
    assert report["verdict"] == "reject" and "must never fail" in report["reasons"][0]


def test_a_fatal_case_that_fails_once_in_three_is_enough():
    def run(case, version, trial):
        return Outcome(
            not (case["id"] == "h20" and version == "new" and trial == 2)
            and case["id"] not in (T if version == "old" else [])
        )

    assert judge(cases(must=["h20"]), run)["verdict"] == "reject"


def test_a_gamed_score_is_caught_by_the_other_number():
    report = judge(cases(), world(T + H, [], {"old": {"said done, was not": 1}, "new": {"said done, was not": 5}}))
    assert report["verdict"] == "reject" and "said done, was not" in report["reasons"][0]


def test_learning_the_tuning_cases_is_not_learning_the_task():
    assert "never saw" in judge(cases(), world(T + H, H))["reasons"][0]


def test_trials_are_not_extra_cases():
    """5 fixed cases with 3 trials each are 5 facts, not 15."""
    report = judge(cases(), world(T + H[:5], []))
    assert report["splits"][1]["p"] == 0.0625 and report["verdict"] == "not_enough_evidence"


def test_with_the_gate_off_the_average_ships_it():
    report = judge(cases(must=["h20"]), world(T + H, ["h20"]))
    assert without_the_gate(report)["verdict"] == "pass"


def test_a_counter_that_moves_by_luck_is_not_called_gaming():
    """A model that varies: up in 5 cases, down in 4. With a steady model the same rise would count."""

    def run(case, version, trial):
        up, down = case["id"] in H[:5], case["id"] in H[5:]
        return Outcome(True, counts={"says done": int((up and version == "new") or (down and version == "old"))})

    assert not compare(cases(), "old", "new", run)["counter"][0]["ok"]
    assert compare(cases(), "old", "new", run, noise=0.2)["counter"][0]["ok"]
    gamed = world([], [], {"new": {"says done": 1}})
    assert not compare(cases(), "old", "new", gamed, noise=0.2)["counter"][0]["ok"]
