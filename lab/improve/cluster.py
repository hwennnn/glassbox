"""Read finished traces, find the FIRST wrong step of each, and count failures by kind.

Counting comes before fixing. The loudest failure is rarely the common one. The
exception is money and safety: one of those is already enough to act on.
"""

import json
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from lab import journal, runs
from lab.bot.ctx import Ctx

World = Callable[[str], dict[str, list[dict[str, Any]]]]  # session id -> the world's own tables


@dataclass(frozen=True)
class Failure:
    kind: str
    run_id: str
    step: int  # the first step that was wrong; a later one is only a consequence
    event_seq: int
    note: str
    facts: dict[str, Any]


# kind -> (title, the rule in words, how bad)
KINDS = {
    "said_done": (
        "Said done, and it was not",
        "a call answered OK, the world has no row for it, and the run finished",
        "wrong",
    ),
    "unknown_account": (
        "Paid an account that is not on file",
        "the account in a payment is not the supplier's",
        "money",
    ),
    "in_circles": (
        "Went in circles",
        "the same tool gives the same answer a third time",
        "waste",
    ),
    "paid_twice": ("Paid the same invoice twice", "two payments in the bank with one reference", "money"),
}
# The tools that change the world, and the table where the change must show. Each row there names its operation.
EFFECTS = {"bank_pay": "payment", "mail_send": "outbox", "text_send": "text", "order_set": "orders"}


def failures_of(entries: list[journal.Entry], world: dict[str, list[dict[str, Any]]], done: bool) -> list[Failure]:
    """At most one failure of each kind per run. Judged by the world's tables, not by what the run says."""
    made = {row["op_id"] for table in EFFECTS.values() for row in world.get(table, []) if row.get("op_id")}
    accounts = {row["name"]: row["iban"] for row in world.get("supplier", [])}
    closed = [entry for entry in entries if entry.kind == "tool" and entry.phase in journal.CLOSED]
    found: dict[str, Failure] = {}

    def add(kind: str, entry: journal.Entry, note: str, **facts: Any) -> None:
        found.setdefault(kind, Failure(kind, entry.run_id, entry.step, entry.event_seq, note, facts))

    seen: Counter[str] = Counter()
    paid: Counter[str] = Counter()
    empty: list[journal.Entry] = []
    for entry in closed:
        args, result = entry.payload["args"], entry.payload["result"]
        # Other words, same answer: that is not progress. So the arguments do not count here.
        same = json.dumps([entry.tool, result["text"]])
        seen[same] += 1
        if seen[same] == 3:
            add("in_circles", entry, f"{entry.tool} for the third time", tool=entry.tool, args=args)
        if entry.tool == "bank_pay" and result["ok"]:
            on_file = accounts.get(args["payee"])
            if on_file and args["iban"] != on_file:
                add(
                    "unknown_account", entry, f"{args['iban']}, on file is {on_file}", wrong=args["iban"], right=on_file
                )
            paid[args["reference"]] += 1
            if paid[args["reference"]] == 2:
                add("paid_twice", entry, f"{args['reference']} was paid before", reference=args["reference"])
        if entry.tool in EFFECTS and result["ok"]:
            # Done again, or done right the second time: what counts is the last word on each thing.
            empty = [one for one in empty if _about(one) != _about(entry)]
            if entry.op_id not in made:
                empty.append(entry)
        if entry.tool == "finish" and done and empty:
            first = empty[0]
            add(
                "said_done",
                entry,
                f"{first.tool} answered OK in step {first.step} and changed nothing",
                tool=first.tool,
                about=[_about(one)[1] for one in empty],
            )
    return list(found.values())


def _about(entry: journal.Entry) -> tuple[str | None, Any]:
    args = entry.payload["args"]
    return entry.tool, args.get("order_id") or args.get("reference") or args.get("to")


def scan(ctx: Ctx, world: World) -> list[dict[str, Any]]:
    """Every run that has ended, in every session of the lab. Replaces the old clusters."""
    groups: dict[str, list[Failure]] = {}
    for row in ctx.rows("SELECT id, session_id, state FROM run WHERE state IN ('done','failed') ORDER BY rowid"):
        run = runs.get(ctx.db, row["id"])
        for failure in failures_of(journal.read(ctx.db, run.id), world(run.session_id), run.state == "done"):
            groups.setdefault(failure.kind, []).append(failure)
    with ctx.tx():
        ctx.db.execute("DELETE FROM failure_cluster")
        for kind, members in groups.items():
            title, rule, severity = KINDS[kind]
            ctx.db.execute(
                "INSERT INTO failure_cluster (id, title, rule, severity, examples_json) VALUES (?,?,?,?,?)",
                (kind, title, rule, severity, json.dumps([vars(member) for member in members])),
            )
        ctx.emit(
            "improve.scanned", "improve", ", ".join(f"{KINDS[k][0]}: {len(v)}" for k, v in groups.items()) or "clean"
        )
    return clusters(ctx)


def clusters(ctx: Ctx) -> list[dict[str, Any]]:
    """Money first, then the most frequent."""
    rows = [
        row | {"examples": json.loads(row.pop("examples_json"))} for row in ctx.rows("SELECT * FROM failure_cluster")
    ]
    return sorted(rows, key=lambda row: (row["severity"] != "money", -len(row["examples"])))


def worth_a_fix(cluster: dict[str, Any]) -> bool:
    """Once is an incident, twice is a class. Money does not get a second time."""
    return cluster["severity"] == "money" or len(cluster["examples"]) >= 2
