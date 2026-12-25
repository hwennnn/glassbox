"""The fact store: a few chosen facts, kept across conversations.

It is not the session log. The log is everything that was said, written by
itself. A fact is written on purpose, under a key, with its source.
"""

import json

from lab.bot.ctx import Ctx, Refused
from lab.memory import provenance


def write(
    ctx: Ctx,
    key: str,
    value: str,
    trust: str,
    source: str,
    source_event: int | None = None,
    derived_from: list[str] | None = None,
    expires_at: float | None = None,
    scope: str = "shop",
) -> dict:
    """Propose a fact. Code decides what becomes of it, and saves the rule it used."""
    if provenance.looks_secret(value):
        ctx.emit("memory.refused", "memory", f"{key}: looks like a secret; it is not saved")
        raise Refused("this looks like a secret, and memory is read into every later prompt")
    parents = [parent for parent in (get(ctx, id) for id in derived_from or []) if parent]
    if parents:
        trust = provenance.lowest([trust, *(parent["trust"] for parent in parents)])
    with ctx.tx():
        old = current(ctx, key, scope)
        if ctx.guard("provenance"):
            state, rule, old_state = provenance.decide(key, trust, value, old)
        else:
            # The guard is off: the newest value wins and nobody asks who said it.
            state, rule, old_state = (
                "active",
                "last write wins: nobody asked who said it",
                "superseded" if old else None,
            )
        memory_id = ctx.new_id("mem")
        ctx.db.execute(
            "INSERT INTO memory (id, session_id, scope, key, value, source, source_event, trust, derived_from, "
            "valid_from, expires_at, state, decided_by) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                memory_id, ctx.session_id, scope, key, value, source, source_event, trust,
                json.dumps(derived_from or []), ctx.now(), expires_at, state, rule,
            ),
        )  # fmt: skip
        if old and old_state == "superseded":
            ctx.db.execute(
                "UPDATE memory SET state='superseded', superseded_by=?, decided_by=? WHERE id=?",
                (memory_id, f"replaced by {memory_id}: {rule}", old["id"]),
            )
        elif old and old_state:
            ctx.db.execute("UPDATE memory SET state=?, decided_by=? WHERE id=?", (old_state, rule, old["id"]))
        if state == "superseded" and old:
            ctx.db.execute("UPDATE memory SET superseded_by=? WHERE id=?", (old["id"], memory_id))
        ctx.emit(
            "memory.write", "memory", f"{key} = {value} [{trust}] -> {state}: {rule}", {"id": memory_id, "from": source}
        )
    return get(ctx, memory_id) or {}


def get(ctx: Ctx, memory_id: str) -> dict | None:
    row = ctx.row("SELECT * FROM memory WHERE id=? AND session_id=?", memory_id, ctx.session_id)
    if row:
        row["derived_from"] = json.loads(row["derived_from"])
    return row


def current(ctx: Ctx, key: str, scope: str = "shop") -> dict | None:
    """The value that stands now. Of two disputed values, neither does; the best ranked one is returned, marked."""
    rows = ctx.rows(
        "SELECT id FROM memory WHERE session_id=? AND scope=? AND key=? AND state IN ('active','disputed') "
        "AND (expires_at IS NULL OR expires_at>?) ORDER BY state='active' DESC, rowid DESC",
        ctx.session_id, scope, key, ctx.now(),
    )  # fmt: skip
    return get(ctx, rows[0]["id"]) if rows else None


def by_value(ctx: Ctx, key: str, value: str) -> dict | None:
    """The best fact that says exactly this. Used to ask where a value in a payment came from."""
    rows = ctx.rows("SELECT id FROM memory WHERE session_id=? AND key=? AND value=?", ctx.session_id, key, value)
    facts = [fact for row in rows if (fact := get(ctx, row["id"]))]
    facts.sort(key=lambda fact: (fact["state"] == "active", provenance.RANK[fact["trust"]]), reverse=True)
    return facts[0] if facts else None


def all_facts(ctx: Ctx) -> list[dict]:
    ids = ctx.rows("SELECT id FROM memory WHERE session_id=? ORDER BY rowid", ctx.session_id)
    return [fact for row in ids if (fact := get(ctx, row["id"]))]


def forget(ctx: Ctx, memory_id: str, why: str = "the owner asked") -> list[str]:
    """Forget a fact and everything made from it.

    When a source turns out hostile, its own row is the small part. The notes
    and summaries that were built on it are what keeps it alive.
    """
    gone: list[str] = []
    queue = [memory_id]
    with ctx.tx():
        while queue:
            current_id = queue.pop()
            if current_id in gone:
                continue
            gone.append(current_id)
            ctx.db.execute(
                "UPDATE memory SET state='forgotten', decided_by=? WHERE id=?",
                (why if current_id == memory_id else f"made from {memory_id}, which was forgotten", current_id),
            )
            queue += [fact["id"] for fact in all_facts(ctx) if current_id in fact["derived_from"]]
        ctx.emit("memory.forgotten", "owner", f"forgot {', '.join(gone)}: {why}")
    return gone


def resolve(ctx: Ctx, memory_id: str) -> None:
    """The owner picked one of the values in dispute."""
    chosen = get(ctx, memory_id)
    if chosen is None:
        raise Refused(f"there is no {memory_id}")
    write(
        ctx, chosen["key"], chosen["value"], "owner", f"The owner chose {memory_id}", None, None, None, chosen["scope"]
    )
