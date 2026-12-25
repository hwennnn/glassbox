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
        version = rollout.new_version(ctx, base, change, candidate_id)
        diff = _diff(rollout.differences(ctx, base, version))
        ctx.db.execute(
            "INSERT INTO candidate (id, title, cluster_id, base, version, level, diff_json, predicts, state) "
            "VALUES (?,?,?,?,?,?,?,?,'draft')",
            (candidate_id, title, cluster_id, base, version, level, json.dumps(diff), predicts),
        )
        ctx.emit("improve.proposed", "improve", f"{candidate_id}: {title} ({base} -> {version})", {"diff": diff})
    return candidate_id


def _diff(changes: list[dict[str, Any]]) -> list[str]:
    lines = []
    for one in changes:
        name = "" if one["name"] == "a rule" else f"{one['name']}: "
        lines += [f"- {name}{one['old']}"] if one["old"] is not None else []
        lines += [f"+ {name}{one['new']}"] if one["new"] != "nothing" else []
    return lines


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
    base = rollout.live(ctx)  # what it would replace, which may be newer than what it was made from
    moved = row["state"] == "passed" and row["base"] != base
    if row["state"] not in ("draft", "not_enough_evidence", "rejected") and not moved:
        raise Refused(f"{candidate_id} is '{row['state']}'; it was judged before")
    every = cases.all_cases(ctx)
    if not every:
        raise Refused("there are no cases yet, so there is nothing to judge with")
    known = cases.opened(ctx, candidate_id)
    every = [case | {"split": "tune"} if case["id"] in known else case for case in every]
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
        calls: list[int] = []
        record = _recorder(ctx, candidate_id, number, calls)
        report = gate.compare(
            every, base, row["version"], cases.runner(ctx, model, dice, record), trials, dice.noise,
            rollout.differences(ctx, base, row["version"]),
        )  # fmt: skip
        if known:
            report["notes"].append(
                f"{len(known)} cases were secret once and were opened when a change passed. This change was written "
                "after that, so for it they are open cases. It needs new secret ones."
            )
        if number > 1:
            report["notes"].append(
                f"This change was judged {number} times. Whoever tries until it passes will see it pass: "
                "each try is one more chance for luck."
            )
        if not ctx.guard("release_gate"):
            report = gate.without_the_gate(report)
        total = ctx.row(
            "SELECT SUM(cost) AS cost, (SELECT MAX(rowid) FROM candidate) AS newest FROM eval_try "
            "WHERE candidate_id=? AND round=?",
            candidate_id, number,
        )  # fmt: skip
        assert total is not None
        report |= {"seed": dice.seed, "round": number, "calls": sum(calls), "cost": round(total["cost"], 6)}
        report["written_until"] = total["newest"]  # changes up to this one were written before anybody saw the verdict
        state = {"pass": "passed", "reject": "rejected"}.get(report["verdict"], report["verdict"])
        ctx.db.execute(
            "UPDATE candidate SET state=?, base=?, report_ref=? WHERE id=?",
            (state, base, ctx.put(json.dumps(report)), candidate_id),
        )
        status = "ok" if state == "passed" else "fail"
        shown = cases.without_secrets(ctx, report)
        ctx.emit("improve.judged", "gate", f"{candidate_id}: {state}. {report['reasons'][0]}", shown, status)
    return shown


def _recorder(ctx: Ctx, candidate_id: str, number: int, calls: list[int]) -> cases.Record:
    """The gate's calls belong to no run, so they get rows of their own: the bytes, the answer, the price.

    One row for each try. Where it looked again before it said done, the last call holds the ones before it.
    """

    def record(case: dict, version: str, trial: int, made: list[tuple[str, dict]], outcome: gate.Outcome) -> None:
        calls.append(len(made))
        tokens = sum(count(request) for request, _ in made)
        output = sum(count(reply["text"] + blobs.canonical(reply["calls"])) for _, reply in made)
        request, reply = made[-1]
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
    """Of a secret case only the numbers: its prompt is the case."""
    hidden = cases.secret(ctx)
    found = []
    for row in ctx.rows("SELECT * FROM eval_try WHERE candidate_id=? ORDER BY rowid", candidate_id):
        row["passed"] = bool(row["passed"])
        if row["case_id"] in hidden:
            row |= {"case_id": hidden[row["case_id"]], "request_ref": "", "reply_ref": "", "note": ""}
        if case_id in (None, row["case_id"]):
            found.append(row)
    return found
