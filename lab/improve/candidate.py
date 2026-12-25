"""One change, as a new config version, with the reason it was made.

One at a time: of five changes made together nobody can tell which one helped.
And as strong as it can be: a limit that code enforces beats a sentence that
asks the model nicely.
"""

import json
from typing import Any

from lab.bot.ctx import Ctx, Refused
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


def judge(ctx: Ctx, candidate_id: str, model: cases.Model) -> dict[str, Any]:
    """Run the gate and write down what it said. The report is saved whole, so the verdict can be checked later."""
    row = ctx.row("SELECT * FROM candidate WHERE id=?", candidate_id)
    if row is None:
        raise Refused(f"there is no {candidate_id}")
    if row["state"] not in ("draft", "not_enough_evidence", "rejected"):
        raise Refused(f"{candidate_id} is '{row['state']}'; it was judged before")
    every = cases.all_cases(ctx)
    if not every:
        raise Refused("there are no cases yet, so there is nothing to judge with")
    report = gate.compare(every, row["base"], row["version"], cases.runner(ctx, model))
    if not ctx.guard("release_gate"):
        report = gate.without_the_gate(report)
    state = {"pass": "passed", "reject": "rejected", "not_enough_evidence": "not_enough_evidence"}[report["verdict"]]
    with ctx.tx():
        ctx.db.execute(
            "UPDATE candidate SET state=?, report_ref=? WHERE id=?", (state, ctx.put(json.dumps(report)), candidate_id)
        )
        status = "ok" if state == "passed" else "fail"
        ctx.emit("improve.judged", "gate", f"{candidate_id}: {state}. {report['reasons'][0]}", report, status)
    return report
