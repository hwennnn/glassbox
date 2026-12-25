"""How often does luck win? The gate against a model that varies, many times over.

    uv run python -m lab.improve.luck [seeds]

It lets the month of lesson 16 pass, freezes its cases, and judges the same three
changes once for each seed. The first change is no change at all: the old version
against an exact copy of itself. Whatever ships there shipped by luck.
"""

import sys
from collections import Counter
from dataclasses import replace
from typing import Any

from lab.bot.ctx import Ctx
from lab.improve import cases, gate, rollout, stats
from lab.improve.api import simulated
from lab.improve.presets import PRESETS
from lab.lessons import lesson_16
from lab.lessons.play import play

NOISE = 0.2


def table(ctx: Ctx, seeds: int, noise: float = NOISE) -> list[dict[str, Any]]:
    versions = {"a copy of the old version": rollout.new_version(ctx, "v1", {}, "luck")}
    for name in ("read_back", "four_orders"):
        versions[PRESETS[name]["title"]] = rollout.new_version(ctx, "v1", PRESETS[name]["change"], "luck")
    every, rows = cases.all_cases(ctx), []
    for title, version in versions.items():
        for trials in (1, 3):
            seen: Counter[str] = Counter()
            fixed = 0
            for seed in range(seeds):
                run = cases.runner(ctx, simulated, cases.Dice(noise, seed))
                report = gate.compare(every, "v1", version, run, trials, noise)
                seen[report["verdict"]] += 1
                fixed += report["splits"][1]["fixed"]
                # The naive rule: one number for each version, and the higher one ships.
                seen["average up"] += sum(split["new_pass"] - split["base_pass"] for split in report["splits"]) > 0
            rows.append(
                {"change": title, "trials": trials, "fixed": fixed / seeds}
                | {name: seen[name] / seeds for name in COLUMNS}
            )
    return rows


def _version(ctx: Ctx, title: str) -> str:
    change = next(preset["change"] for preset in PRESETS.values() if preset["title"] == title)
    return rollout.new_version(ctx, "v1", change, "luck")


COLUMNS = ("average up", "pass", "reject", "not_enough_evidence")


def main(seeds: int) -> None:
    def judge_all(game: Any) -> bool:
        ctx = Ctx(game.conn, lesson_16.runs.get_session(game.conn, game.session_id))
        lesson_16._find_and_freeze(game, ctx)
        print(f"{len(cases.all_cases(ctx))} cases, noise {NOISE:.0%}, {seeds} seeds\n")
        print(f"{'change':<44} trials  average up  gate: pass  reject  not enough")
        rows = table(ctx, seeds)
        for row in rows:
            up, passed, rejected, unsure = (f"{row[name]:.0%}" for name in COLUMNS)
            print(f"{row['change']:<44} {row['trials']:>6}  {up:>10}  {passed:>10}  {rejected:>6}  {unsure:>10}")
        good = PRESETS["read_back"]["title"]
        steady = gate.compare(cases.all_cases(ctx), "v1", _version(ctx, good), cases.runner(ctx, simulated), 1)
        could, fixed = (
            steady["splits"][1]["fixed"],
            next(r["fixed"] for r in rows if (r["change"], r["trials"]) == (good, 3)),
        )
        need = stats.cases_for(fixed / could)
        print(f"\n{good}, 3 trials: {fixed:.1f} of {could} secret cases fixed on average.")
        print(f"The proof takes {stats.fewest_wins()}.", end=" ")
        print(f"To get it in 9 of 10 seeds it would take {need} such cases.")
        return False

    lesson = replace(lesson_16.LESSON, person=judge_all)
    play(lesson, lesson.variants[1], out=lambda _: None)


if __name__ == "__main__":
    main(int(sys.argv[1]) if len(sys.argv) > 1 else 40)
