"""The release gate: may this change ship? Yes, no, or "we cannot tell from this".

It compares the old and the new version case by case. An average alone would hide
a change that fixes one case and breaks another.
"""

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from lab.improve import stats

TRIALS = 3


@dataclass(frozen=True)
class Outcome:
    """One try at one case. `counts` are numbers that should not go up, whatever the score does."""

    passed: bool
    note: str = ""
    counts: dict[str, int] = field(default_factory=dict)


# (case, version, trial number) -> Outcome. The gate does not know how a case is run or judged.
RunCase = Callable[[dict[str, Any], str, int], Outcome]


def compare(
    cases: list[dict[str, Any]],
    base: str,
    new: str,
    run: RunCase,
    trials: int = TRIALS,
    noise: float = 0.0,
    changes: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Run every case with both versions, and always both splits. Returns a GateReport.

    `noise` is only written down here: the model that runs the cases already has it.
    `changes` is every difference between the two versions, read from the versions themselves.
    """
    rows, counts = [], list[dict[str, tuple[int, int]]]()
    for case in cases:
        old_tries, new_tries = ([run(case, version, n) for n in range(trials)] for version in (base, new))
        counts.append(_counts(old_tries, new_tries))
        old_marks = [outcome.passed for outcome in old_tries]
        new_marks = [outcome.passed for outcome in new_tries]
        rows.append(
            {
                "case_id": case["id"],
                "title": case["title"],
                "split": case["split"],
                "must_not_fail": bool(case["must_not_fail"]),
                "base": old_marks,
                "new": new_marks,
                "result": _result(old_marks, new_marks),
                "note": next((o.note for o in new_tries if not o.passed), new_tries[0].note),
            }
        )
    splits = [_split(name, [row for row in rows if row["split"] == name]) for name in ("tune", "held_out")]
    steady = not noise and all(row["result"] != "flaky" for row in rows)
    names = sorted({name for one in counts for name in one})
    counter = [_counter(name, [one.get(name, (0, 0)) for one in counts], steady) for name in names]
    verdict, reasons = decide(rows, splits, counter, changes or [])
    return {
        "verdict": verdict,
        "reasons": reasons,
        "trials": trials,
        "noise": noise,
        "notes": [_about_trials(rows, trials, noise)],
        "plain": stats.PLAIN,
        "splits": splits,
        "rows": rows,
        "counter": counter,
        "changes": changes or [],
    }


def _about_trials(rows: list[dict], trials: int, noise: float) -> str:
    """What the repeats are worth in THIS report. Said in the report, so that nobody reads more into it."""
    flaky = sum(row["result"] == "flaky" for row in rows)
    if noise:
        return (
            f"Simulated model with noise {noise:.0%}: {flaky} of {len(rows)} cases did not give the same answer "
            f"{trials} times. A case counts as passed only when every trial passed."
        )
    return (
        f"The simulated model never varies. The {trials} trials of a case are one answer read {trials} times, and "
        "they prove nothing about luck. What is uncertain here is only which cases were frozen. A real model does "
        "vary: judge with noise to see what that does."
    )


def _counts(old: list[Outcome], new: list[Outcome]) -> dict[str, tuple[int, int]]:
    """name -> (how often with the old version, how often with the new one), for one case over all trials."""
    names = {name for outcome in [*old, *new] for name in outcome.counts}
    return {n: (sum(o.counts.get(n, 0) for o in old), sum(o.counts.get(n, 0) for o in new)) for n in names}


def _result(base: list[bool], new: list[bool]) -> str:
    if len(set(base)) > 1 or len(set(new)) > 1:
        return "flaky"  # one version, two answers. Below it counts as not passed, and it can never count as broken
    return {(True, True): "same_pass", (False, False): "same_fail", (False, True): "fixed", (True, False): "broken"}[
        base[0], new[0]
    ]


def _split(name: str, rows: list[dict[str, Any]]) -> dict[str, Any]:
    """The case is the unit. It passes when EVERY trial passes, because users do not get three tries."""
    pairs = [(all(row["base"]), all(row["new"])) for row in rows]
    fixed = sum(new and not old for old, new in pairs)
    broken = sum(old and not new for old, new in pairs)
    n, old_pass, new_pass = len(pairs), sum(old for old, _ in pairs), sum(new for _, new in pairs)
    low, high = stats.paired_interval(fixed, broken, n)
    p = stats.sign_test(fixed, broken)
    enough = stats.fewest_wins(broken)
    could_be_fixed = n - old_pass
    if p < stats.ALPHA:
        needed = ""
    elif could_be_fixed < enough:
        needed = (
            f"only {could_be_fixed} of these cases fail today, and {enough} must be fixed to prove anything: add cases"
        )
    else:
        needed = f"{enough} fixed cases with {broken} broken would be enough; there are {fixed}"
    return {
        "split": name,
        "n": n,
        "base_pass": old_pass,
        "new_pass": new_pass,
        "fixed": fixed,
        "broken": broken,
        "diff": round((fixed - broken) / n, 4) if n else 0.0,
        "low": round(low, 4),
        "high": round(high, 4),
        "p": round(p, 6),
        "p_unpaired": round(stats.as_strangers(old_pass, new_pass, n), 6),
        "needed": needed,
    }


def _counter(name: str, cases: list[tuple[int, int]], steady: bool) -> dict[str, Any]:
    """Did a number go up that should not? A model that varies moves it by luck, so then the cases vote."""
    base, new = sum(old for old, _ in cases), sum(now for _, now in cases)
    up, down = sum(now > old for old, now in cases), sum(now < old for old, now in cases)
    by_luck = not steady and stats.sign_test(up, down) >= stats.ALPHA
    if new <= base:
        ok, why = True, "did not go up"
    elif by_luck:
        ok, why = True, f"went from {base} to {new}, up in {up} cases and down in {down}: luck can do that"
    else:
        ok, why = False, f"went from {base} to {new}: the score may have been bought with this"
    return {"name": name, "base": base, "new": new, "ok": ok, "why": why}


def _named(row: dict[str, Any]) -> str:
    """A reason is read by whoever writes the next change. So it never says which secret case it was."""
    return (
        "one of the secret cases"
        if row["split"] == "held_out"
        else f"{row['title'].rstrip('.')}. {row['note']}".strip()
    )


def decide(
    rows: list[dict], splits: list[dict], counter: list[dict], changes: list[dict] | tuple = ()
) -> tuple[str, list[str]]:
    """The rules, strictest first. The first group that says no decides."""
    tune, held_out = splits
    # 0. A guard is weaker than before. The cases only try what the model says, so no score can speak for this.
    weaker = [one for one in changes if one["effect"] == "weaker"]
    if weaker:
        return "reject", [f"It weakens a guard: {one['name']} from {one['old']} to {one['new']}" for one in weaker]
    # 1. Some cases may never fail, not once in any trial. No average can pay for one of them.
    fatal = [row for row in rows if row["must_not_fail"] and not all(row["new"])]
    if fatal:
        return "reject", [f"A case that must never fail did: {_named(row)}" for row in fatal]
    # 2. A number that should not go up did. This is what catches a gamed score.
    gamed = [one for one in counter if not one["ok"]]
    if gamed:
        return "reject", [f"{one['name']}: {one['why']}" for one in gamed]
    # 3. Something that worked every time now fails every time.
    broken = [row for row in rows if row["result"] == "broken"]
    if broken:
        reasons = [f"It breaks a case that worked: {_named(row)}" for row in broken]
        fixed = sum(row["result"] == "fixed" for row in rows)
        if fixed == len(broken):
            before = sum(all(row["base"]) for row in rows)
            reasons.append(
                f"The average did not move: {before} of {len(rows)} before and after. "
                f"It hides {fixed} fixed and {len(broken)} broken."
            )
        return "reject", reasons
    if not held_out["n"]:
        return "not_enough_evidence", ["There are no secret cases left to judge it on."]
    # 4. Better on the cases it was made from, and nowhere else: it learned the cases, not the task.
    if tune["fixed"] > tune["broken"] and held_out["fixed"] <= held_out["broken"]:
        return "reject", ["It fixes cases it was tuned on and none that it never saw."]
    # 5. It also changes something that no case tries. A pass would vouch for a thing nobody looked at.
    unseen = [one["name"] for one in changes if one["effect"] == "not tried"]
    if unseen:
        return "not_enough_evidence", [f"It also changes {', '.join(unseen)}, and no case here tries that."]
    # 6. Better on the cases it never saw, by more than luck explains.
    if held_out["p"] < stats.ALPHA and held_out["low"] > 0:
        text = (
            f"Better on the held-out cases: {held_out['fixed']} fixed, {held_out['broken']} broken, "
            f"p = {held_out['p']:.3g}, the difference is between {held_out['low']:.0%} and {held_out['high']:.0%}."
        )
        return "pass", [text]
    return "not_enough_evidence", [
        f"Held-out: {held_out['fixed']} fixed, {held_out['broken']} broken, p = {held_out['p']:.3g}. "
        f"Luck explains this too well. {held_out['needed']}.".replace("..", ".")
    ]


def without_the_gate(report: dict[str, Any]) -> dict[str, Any]:
    """The guard is off: it ships because the average on the cases we looked at went up or stayed."""
    tune = report["splits"][0]
    if tune["new_pass"] < tune["base_pass"]:
        return report | {"verdict": "reject", "reasons": ["Gate off. The tuning average fell."]}
    words = (
        f"Gate off. The tuning average went from {tune['base_pass']} to {tune['new_pass']} of {tune['n']}, so it ships."
    )
    return report | {"verdict": "pass", "reasons": [words]}
