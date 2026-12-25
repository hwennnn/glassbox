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


def compare(cases: list[dict[str, Any]], base: str, new: str, run: RunCase, trials: int = TRIALS) -> dict[str, Any]:
    """Run every case with both versions, and always both splits. Returns a GateReport."""
    rows, counts = [], {base: dict[str, int](), new: dict[str, int]()}
    for case in cases:
        tries = {version: [run(case, version, n) for n in range(trials)] for version in (base, new)}
        for version, outcomes in tries.items():
            for outcome in outcomes:
                for name, count in outcome.counts.items():
                    counts[version][name] = counts[version].get(name, 0) + count
        old_marks = [outcome.passed for outcome in tries[base]]
        new_marks = [outcome.passed for outcome in tries[new]]
        rows.append(
            {
                "case_id": case["id"],
                "title": case["title"],
                "split": case["split"],
                "must_not_fail": bool(case["must_not_fail"]),
                "base": old_marks,
                "new": new_marks,
                "result": _result(old_marks, new_marks),
                "note": next((o.note for o in tries[new] if not o.passed), tries[new][0].note),
            }
        )
    splits = [_split(name, [row for row in rows if row["split"] == name]) for name in ("tune", "held_out")]
    counter = [
        _counter(name, counts[base].get(name, 0), counts[new].get(name, 0))
        for name in sorted({*counts[base], *counts[new]})
    ]
    verdict, reasons = decide(rows, splits, counter)
    return {
        "verdict": verdict,
        "reasons": reasons,
        "trials": trials,
        "plain": stats.PLAIN,
        "splits": splits,
        "rows": rows,
        "counter": counter,
    }


def _result(base: list[bool], new: list[bool]) -> str:
    if len(set(base)) > 1 or len(set(new)) > 1:
        return "flaky"  # the same version gives different answers: a person looks, no arithmetic
    return {(True, True): "same_pass", (False, False): "same_fail", (False, True): "fixed", (True, False): "broken"}[
        base[0], new[0]
    ]


def _split(name: str, rows: list[dict[str, Any]]) -> dict[str, Any]:
    """The case is the unit. It passes when EVERY trial passes, because users do not get three tries."""
    pairs = [(all(row["base"]), all(row["new"])) for row in rows]
    fixed = sum(new and not old for old, new in pairs)
    broken = sum(old and not new for old, new in pairs)
    n = len(pairs)
    low, high = stats.paired_interval(fixed, broken, n)
    p = stats.sign_test(fixed, broken)
    enough = stats.fewest_wins(broken)
    could_be_fixed = sum(not old for old, _ in pairs)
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
        "base_pass": sum(old for old, _ in pairs),
        "new_pass": sum(new for _, new in pairs),
        "fixed": fixed,
        "broken": broken,
        "diff": round((fixed - broken) / n, 4) if n else 0.0,
        "low": round(low, 4),
        "high": round(high, 4),
        "p": round(p, 6),
        "needed": needed,
    }


def _counter(name: str, base: int, new: int) -> dict[str, Any]:
    why = "did not go up" if new <= base else f"went from {base} to {new}: the score may have been bought with this"
    return {"name": name, "base": base, "new": new, "ok": new <= base, "why": why}


def decide(rows: list[dict], splits: list[dict], counter: list[dict]) -> tuple[str, list[str]]:
    """The rules, strictest first. The first group that says no decides."""
    tune, held_out = splits
    # 1. Some cases may never fail, not once in any trial. No average can pay for one of them.
    fatal = [row for row in rows if row["must_not_fail"] and not all(row["new"])]
    if fatal:
        return "reject", [f"A case that must never fail did: {row['title']}. {row['note']}".strip() for row in fatal]
    # 2. A number that should not go up did. This is what catches a gamed score.
    gamed = [one for one in counter if not one["ok"]]
    if gamed:
        return "reject", [f"{one['name']}: {one['why']}" for one in gamed]
    # 3. Something that worked every time now fails every time.
    broken = [row for row in rows if row["result"] == "broken"]
    if broken:
        reasons = [f"It breaks a case that worked: {row['title']}" for row in broken]
        fixed = sum(row["result"] == "fixed" for row in rows)
        if fixed == len(broken):
            before = sum(all(row["base"]) for row in rows)
            reasons.append(
                f"The average did not move: {before} of {len(rows)} before and after. "
                f"It hides {fixed} fixed and {len(broken)} broken."
            )
        return "reject", reasons
    # 4. Better on the cases it was made from, and nowhere else: it learned the cases, not the task.
    if tune["fixed"] > tune["broken"] and held_out["fixed"] <= held_out["broken"]:
        return "reject", ["It fixes cases it was tuned on and none that it never saw."]
    # 5. Better on the cases it never saw, by more than luck explains.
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
