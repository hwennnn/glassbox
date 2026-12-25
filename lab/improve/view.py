"""ImproveView: clusters, cases, changes, versions and rollouts as one JSON value."""

import json
from typing import Any

from lab.bot.ctx import Ctx
from lab.improve import cases, cluster, rollout


def improve_view(ctx: Ctx) -> dict[str, Any]:
    rollout.ensure_first(ctx)
    return {
        "clusters": [_cluster(ctx, row) for row in cluster.clusters(ctx)],
        "cases": [_case(row) for row in cases.for_the_proposer(ctx)],
        "candidates": [_candidate(ctx, row) for row in ctx.rows("SELECT * FROM candidate ORDER BY rowid")],
        "versions": [_version(ctx, row) for row in ctx.rows("SELECT * FROM config ORDER BY rowid")],
        "rollouts": [
            {
                "at": row["at"],
                "action": row["action"],
                "from": row["from_version"],
                "to": row["to_version"],
                "why": row["why"],
                "not_undone": json.loads(row["not_undone_json"]),
            }
            for row in ctx.rows("SELECT * FROM rollout ORDER BY id")
        ],
    }


def _cluster(ctx: Ctx, row: dict[str, Any]) -> dict[str, Any]:
    """All are counted. The runs behind secret cases are not named: whoever fixes this would read them."""
    may_see = [one for one in row["examples"] if not cases.is_secret_step(ctx, one["run_id"], one["step"])]
    return {
        **{name: row[name] for name in ("id", "title", "rule", "severity")},
        "count": len(row["examples"]),
        "secret": len(row["examples"]) - len(may_see),
        "examples": [{name: one[name] for name in ("run_id", "step", "event_seq", "note")} for one in may_see],
    }


def _case(row: dict[str, Any]) -> dict[str, Any]:
    return row | {"expect": {"check": row["expect"]["check"], "words": row["expect"]["words"]}}


def _candidate(ctx: Ctx, row: dict[str, Any]) -> dict[str, Any]:
    names = ("id", "title", "cluster_id", "base", "version", "level", "predicts", "state")
    report = cases.without_secrets(ctx, json.loads(ctx.get(row["report_ref"]))) if row["report_ref"] else None
    return {**{name: row[name] for name in names}, "diff": json.loads(row["diff_json"]), "report": report}


def _version(ctx: Ctx, row: dict[str, Any]) -> dict[str, Any]:
    share = ctx.row("SELECT * FROM config_share WHERE version=?", row["version"]) or {
        "share": 0,
        "from_candidate": None,
    }
    of_version = {one["id"] for one in ctx.rows("SELECT id FROM run WHERE config_version=?", row["version"])}
    bad = {example["run_id"] for group in cluster.clusters(ctx) for example in group["examples"]}
    return {
        "version": row["version"],
        "state": row["state"],
        "share": share["share"],
        "from_candidate": share["from_candidate"],
        "body": json.loads(row["body_json"]),
        "runs": len(of_version),
        "bad_runs": len(of_version & bad),
    }
