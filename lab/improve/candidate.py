"""One change, as a new config version, with the reason it was made.

One at a time: of five changes made together nobody can tell which one helped.
And as strong as it can be: a limit that code enforces beats a sentence that
asks the model nicely.
"""

import json
from typing import Any

from lab import blobs
from lab.bot.ctx import Ctx, Refused
from lab.config import DEFAULTS
from lab.context import cache
from lab.context.tokens import count
from lab.improve import cases, gate, rollout

LEVELS = ("remove_step", "approval", "check", "rule_text", "memory")  # strongest first


def propose(ctx: Ctx, title: str, cluster_id: str | None, change: dict[str, Any], level: str, predicts: str) -> str:
    if level not in LEVELS:
        raise Refused(f"level is one of {', '.join(LEVELS)}")
    rollout.ensure_first(ctx)
    with ctx.tx():
        base = rollout.live(ctx)
        candidate_id = ctx.new_id("cand")
        old = rollout.body(ctx, base)
        version = rollout.new_version(ctx, base, change, candidate_id)
        diff = []
        for name, value in change.items():
            if name in old and name != "extra_rules":
                diff.append(f"- {name}: {old[name]}")
            diff.append(f"+ {value}" if name == "extra_rules" else f"+ {name}: {value}")
        ctx.db.execute(
            "INSERT INTO candidate (id, title, cluster_id, base, version, level, diff_json, predicts, state) "
            "VALUES (?,?,?,?,?,?,?,?,'draft')",
            (candidate_id, title, cluster_id, base, version, level, json.dumps(diff), predicts),
        )
        ctx.emit("improve.proposed", "improve", f"{candidate_id}: {title} ({base} -> {version})", {"diff": diff})
    return candidate_id


def judge(
    ctx: Ctx,
    candidate_id: str,
    model: cases.Model,
    noise: float | None = None,
    seed: int | None = None,
    trials: int = gate.TRIALS,
) -> dict[str, Any]:
    """Run the gate and write down what it said. The report is saved whole, so the verdict can be checked later."""
    row = ctx.row("SELECT * FROM candidate WHERE id=?", candidate_id)
    if row is None:
        raise Refused(f"there is no {candidate_id}")
    if row["state"] not in ("draft", "not_enough_evidence", "rejected"):
        raise Refused(f"{candidate_id} is '{row['state']}'; it was judged before")
    every = cases.all_cases(ctx)
    if not every:
        raise Refused("there are no cases yet, so there is nothing to judge with")
    settings = ctx.session.settings
    dice = cases.Dice(
        settings.get("gate_noise", 0.0) if noise is None else noise,
        settings.get("gate_seed", 1) if seed is None else seed,
    )
    if not 0 <= dice.noise <= 0.5 or not 1 <= trials <= 10:
        raise Refused("noise goes from 0 to 0.5, and trials from 1 to 10")

    before = ctx.row("SELECT MAX(round) AS n FROM eval_try WHERE candidate_id=?", candidate_id)
    number = ((before and before["n"]) or 0) + 1
    with ctx.tx():
        record = _recorder(ctx, candidate_id, number)
        report = gate.compare(
            every, row["base"], row["version"], cases.runner(ctx, model, dice, record), trials, dice.noise
        )
        if number > 1:
            report["notes"].append(
                f"This change was judged {number} times. Whoever tries until it passes will see it pass: "
                "each try is one more chance for luck."
            )
        if not ctx.guard("release_gate"):
            report = gate.without_the_gate(report)
        total = ctx.row(
            "SELECT COUNT(*) AS calls, SUM(cost) AS cost FROM eval_try WHERE candidate_id=? AND round=?",
            candidate_id, number,
        )  # fmt: skip
        assert total is not None
        report |= {"seed": dice.seed, "round": number, "calls": total["calls"], "cost": round(total["cost"], 6)}
        state = {"pass": "passed", "reject": "rejected"}.get(report["verdict"], report["verdict"])
        ctx.db.execute(
            "UPDATE candidate SET state=?, report_ref=? WHERE id=?", (state, ctx.put(json.dumps(report)), candidate_id)
        )
        status = "ok" if state == "passed" else "fail"
        ctx.emit("improve.judged", "gate", f"{candidate_id}: {state}. {report['reasons'][0]}", report, status)
    return report


def _recorder(ctx: Ctx, candidate_id: str, number: int) -> cases.Record:
    """The gate's calls belong to no run, so they get rows of their own: the bytes, the answer, the price."""

    def record(case: dict, version: str, trial: int, request: str, reply: dict, outcome: gate.Outcome) -> None:
        tokens, output = count(request), count(reply["text"] + blobs.canonical(reply["calls"]))
        cost = cache.price(DEFAULTS, plain=tokens, written=0, cached=0, output=output)
        ctx.db.execute(
            "INSERT INTO eval_try VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                *(candidate_id, number, case["id"], version, trial),
                *(ctx.put(request), ctx.put(reply["raw"]), tokens, output, cost, outcome.passed, outcome.note),
            ),
        )

    return record


def tries(ctx: Ctx, candidate_id: str, case_id: str | None = None) -> list[dict[str, Any]]:
    rows = ctx.rows("SELECT * FROM eval_try WHERE candidate_id=? ORDER BY rowid", candidate_id)
    return [row | {"passed": bool(row["passed"])} for row in rows if case_id in (None, row["case_id"])]
