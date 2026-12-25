"""Starting helpers and hearing from them. The lead sleeps meanwhile: no worker, no tokens.

A slice of the work is a task, and a helper is one attempt at it, as in lesson 14. A helper is a run of its own, so it
has its own context, its own journal and its own small purse. If its process dies, another one reads the journal and
goes on. If the RUN ends without a digest, its slice is a gap. A gap is tried once more, and then it is named.
"""

import json
import re
import sqlite3
from typing import Any

from lab import runs
from lab.bot import workers
from lab.bot.ctx import Ctx
from lab.hands import check
from lab.policy.approvals import tell

MOST = 8  # helpers at once. More of them read faster, and one lead cannot check more
TRIES = 2


def brief(slice_: str, writes: bool) -> str:
    """All that a helper knows. It has not seen the talk before it, so everything it needs must stand here."""
    text = (
        f"Read these contracts: {slice_}. For each one, find the last day on which we can write to end it."
        " Give one line for each: contract | day | document | the exact words."
        " If a document changes another contract, give a line for that one too."
    )
    return text + (" Then write the April ones on the list ORD-90 yourself." if writes else "")


def start(ctx: Ctx, lead: str, slices: list[str]) -> list[str]:
    if not 1 <= len(slices) <= MOST:
        raise ValueError(f"between 1 and {MOST} helpers")
    ids = []
    for slice_ in slices:
        spec = brief(slice_, bool(ctx.session.settings.get("helpers_write")))
        ids.append(workers.create_task(ctx, slice_, spec, owner_addr=lead))
        _launch(ctx, ids[-1], attempt=1)
    return ids


def _launch(ctx: Ctx, task_id: str, attempt: int) -> None:
    settings = ctx.session.settings
    agent = "reader_writer" if settings.get("helpers_write") else "reader"
    # The second try gets a bigger purse. The same try with the same purse would end the same way.
    workers.launch(ctx, task_id, agent=agent, budget_limit=attempt * settings.get("helper_budget", 0.1))


def tick(conn: sqlite3.Connection) -> None:
    for row in conn.execute("SELECT id, session_id FROM run WHERE agent = 'lead' AND state = 'parked'").fetchall():
        ctx = Ctx(conn, runs.get_session(conn, row["session_id"]), row["id"])
        workers.settle_ended_runs(ctx)
        tasks = ctx.rows("SELECT * FROM task WHERE owner_addr=? ORDER BY rowid", row["id"])
        for task in tasks:
            tries = len(ctx.rows("SELECT 1 FROM dispatch WHERE task_id=?", task["id"]))
            if task["state"] == "ready" and tries < TRIES and _checks(ctx):
                _launch(ctx, task["id"], tries + 1)
                task["state"] = "running"
        if waiting(ctx, row["id"]) and all(task["state"] != "running" for task in tasks):
            _report(ctx, row["id"], tasks)


def waiting(ctx: Ctx, lead: str) -> bool:
    """Has it started helpers whose note it does not have yet? Rows say so, also after a crash or a question."""
    started = ctx.row("SELECT 1 FROM task WHERE owner_addr=?", lead)
    told = ctx.row("SELECT 1 FROM inbound WHERE run_id=? AND kind='helpers'", lead)
    return started is not None and told is None


def _report(ctx: Ctx, lead: str, tasks: list[dict[str, Any]]) -> None:
    """Everybody has ended. The lead gets one note, and wakes."""
    lines = [line for task in tasks for line in _of_task(ctx, task)]
    with ctx.tx():
        run = runs.get(ctx.db, lead)
        tell(ctx.db, lead, "helpers", "HELPERS HAVE ENDED\n" + "\n".join(lines))
        ctx.db.execute("UPDATE wait SET state='done' WHERE run_id=? AND state='open'", (lead,))
        runs.change(ctx.db, run, state="ready", wait_reason=None)
        at = Ctx(ctx.db, ctx.session, lead, run.step)
        at.emit("helpers.ended", "helpers", f"All {len(tasks)} slices have ended. The lead wakes with one note")


def _of_task(ctx: Ctx, task: dict[str, Any]) -> list[str]:
    contracts = re.findall(r"D-\d+", task["title"])
    row = ctx.row(
        "SELECT g.* FROM digest g JOIN dispatch d ON d.run_id=g.run_id WHERE d.task_id=? AND d.state='done'",
        task["id"],
    )
    given = json.loads(row["lines_json"]) if row else []
    if not _checks(ctx):
        return given  # believed as it is. Who gave no digest is simply not mentioned
    seen = check.digest(ctx.db, row["run_id"], contracts, given) if row else check.Checked([], [], contracts)
    for why in seen.refused:
        ctx.emit("digest.refused", "check", f"{row['run_id'] if row else '?'}: {why}", status="fail")
    out = seen.good + [f"REFUSED {why}. Open it yourself." for why in seen.refused]
    return out + [f"NOT READ {one}: no helper gave a line for it. Open it yourself." for one in seen.missing]


def _checks(ctx: Ctx) -> bool:
    return bool(ctx.session.settings.get("check_digests", True))


def count(ctx: Ctx, lead: str) -> str:
    """The price: what everybody read together, how much of it was new, and the fullest single prompt.

    One head reads its own past again at every step. The cache makes that cheap, so tokens alone would say too much.
    """
    rows = ctx.rows(
        "SELECT run_id, max(estimate) AS fullest, sum(tok_input + tok_written) AS new, sum(tok_cached) AS again,"
        " sum(cost) AS cost FROM model_call WHERE run_id=? OR run_id IN (SELECT d.run_id FROM dispatch d"
        " JOIN task t ON t.id=d.task_id WHERE t.owner_addr=?) GROUP BY run_id",
        lead, lead,
    )  # fmt: skip
    new, again, cost = (sum(row[name] or 0 for row in rows) for name in ("new", "again", "cost"))
    heads = "1 head" if len(rows) == 1 else f"{len(rows)} heads"
    fullest = max(row["fullest"] for row in rows)
    return f"{heads}, ${cost:.4f}: {new:,} new tokens, {again:,} from the cache. The fullest prompt had {fullest:,}"
