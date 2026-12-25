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
from lab.improve import cases, gate, rollout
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
            for seed in range(seeds):
                run = cases.runner(ctx, simulated, cases.Dice(noise, seed))
                report = gate.compare(every, "v1", version, run, trials, noise)
                seen[report["verdict"]] += 1
                # The naive rule: one number for each version, and the higher one ships.
                seen["average up"] += sum(split["new_pass"] - split["base_pass"] for split in report["splits"]) > 0
            rows.append({"change": title, "trials": trials} | {name: seen[name] / seeds for name in COLUMNS})
    return rows


COLUMNS = ("average up", "pass", "reject", "not_enough_evidence")


def main(seeds: int) -> None:
    def judge_all(game: Any) -> bool:
        ctx = Ctx(game.conn, lesson_16.runs.get_session(game.conn, game.session_id))
        lesson_16._find_and_freeze(game, ctx)
        print(f"{len(cases.all_cases(ctx))} cases, noise {NOISE:.0%}, {seeds} seeds\n")
        print(f"{'change':<44} trials  average up  gate: pass  reject  not enough")
        for row in table(ctx, seeds):
            up, passed, rejected, unsure = (f"{row[name]:.0%}" for name in COLUMNS)
            print(f"{row['change']:<44} {row['trials']:>6}  {up:>10}  {passed:>10}  {rejected:>6}  {unsure:>10}")
        return False

    lesson = replace(lesson_16.LESSON, person=judge_all)
    play(lesson, lesson.variants[1], out=lambda _: None)


if __name__ == "__main__":
    main(int(sys.argv[1]) if len(sys.argv) > 1 else 40)
