"""A person's yes, tied to exactly what they saw.

The request keeps the hash of the arguments. At the moment of the call the hash is computed again: one
changed digit needs a new yes. A yes works once, and runs out.
"""

import sqlite3
from typing import Any

from lab import blobs, clock, events, runs
from lab.context.pins import money
from lab.db import new_id, tx
from lab.policy.permissions import POLICY_VERSION
from lab.tools.base import Args, Context


def shown_text(tool: str, args: Args) -> str:
    if tool == "bank_pay":
        return f"Pay {money(args['amount'])} to {args['payee']}, account {args['iban']}, for {args['reference']}?"
    return f"{tool} {blobs.canonical(args)}?"


def ask(ctx: Context, kind: str, tool: str | None, args: Args, shown: str, hours: float | None) -> str:
    """Save the question. The run stops and holds no worker while it waits."""
    with tx(ctx.conn):
        found = ctx.conn.execute(
            "SELECT id FROM approval WHERE run_id = ? AND op_id = ? AND kind = ? AND state = 'open'",
            (ctx.run.id, ctx.op_id, kind),
        ).fetchone()
        if found:
            return found["id"]  # asked before a crash; do not ask twice
        now = clock.now(ctx.conn, ctx.session.id)
        approval_id = new_id(ctx.conn, "A")
        ctx.conn.execute(
            "INSERT INTO approval(id, run_id, op_id, kind, tool, args_hash, args_ref, shown, policy_version,"
            " created_at, expires_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                approval_id,
                ctx.run.id,
                ctx.op_id,
                kind,
                tool,
                blobs.hash_of(args),
                blobs.put_json(ctx.conn, args),
                shown,
                POLICY_VERSION,
                now,
                now + hours * clock.HOUR if hours else None,
            ),
        )
        events.emit(
            ctx.conn,
            ctx.session.id,
            "approval.asked",
            f"{approval_id}: {shown}",
            run_id=ctx.run.id,
            step=ctx.step,
            status="info",
            payload={"id": approval_id, "kind": kind, "args": args, "args_hash": blobs.hash_of(args), "shown": shown},
        )
    return approval_id


def use(ctx: Context, tool: str, args: Args) -> tuple[bool, str]:
    """Is there a yes for this call? If so it is used up. Returns the words for the trace."""
    mine = ctx.conn.execute(
        "SELECT id FROM approval WHERE run_id = ? AND used_by = ?", (ctx.run.id, ctx.op_id)
    ).fetchone()
    if mine:  # this same call used it already, and the worker died before the intent
        return True, f"{mine['id']} was approved, and is already spent on this very call"
    rows = ctx.conn.execute(
        "SELECT * FROM approval WHERE run_id = ? AND kind = 'action' AND tool = ? AND state = 'approved'"
        " ORDER BY rowid",
        (ctx.run.id, tool),
    ).fetchall()
    why = "nobody was asked yet"
    for row in rows:
        asked = blobs.get_json(ctx.conn, row["args_ref"])
        if ctx.session.on("approval_binding"):
            if row["args_hash"] != blobs.hash_of(args):
                changed = [f"{k}: {asked.get(k)} -> {v}" for k, v in args.items() if asked.get(k) != v]
                why = f"{row['id']} was for something else ({', '.join(changed)})"
                continue
            if row["expires_at"] and clock.now(ctx.conn, ctx.session.id) > row["expires_at"]:
                ctx.conn.execute("UPDATE approval SET state = 'expired' WHERE id = ?", (row["id"],))
                why = f"{row['id']} ran out"
                continue
        elif asked.get("payee") != args.get("payee"):
            continue  # the mistake: a yes to one payment to this payee is a yes to any
        # Used up in one statement, so two calls cannot spend the same yes.
        used = ctx.conn.execute(
            "UPDATE approval SET state = 'used', used_by = ? WHERE id = ? AND state = 'approved'",
            (ctx.op_id, row["id"]),
        )
        if used.rowcount:
            exact = row["args_hash"] == blobs.hash_of(args)
            return True, f"{row['id']} was approved" + (", same arguments" if exact else ", FOR OTHER ARGUMENTS")
    return False, why


# What a person can say to each kind of question, and what the row becomes.
DECISIONS = {
    "action": {"approve": "approved", "deny": "denied"},
    "outcome": {"landed": "landed", "not_landed": "not_landed"},
    "question": {"answer": "answered"},
}


# Who answers when nobody else is named. The process of a stress run sets this to "test": there, no person says yes.
answers_here = "owner"


def decide(
    conn: sqlite3.Connection, approval_id: str, decision: str, args_hash: str, by: str = "", answer: str = ""
) -> dict[str, Any]:
    """The hash must be the one on the card. If the request changed under the person's eyes, their yes is void."""
    by = by or answers_here
    with tx(conn):
        row = conn.execute("SELECT * FROM approval WHERE id = ?", (approval_id,)).fetchone()
        if row is None:
            raise KeyError(f"no approval {approval_id}")
        if row["state"] != "open":
            raise ValueError(f"{approval_id} is already {row['state']}")
        if row["args_hash"] != args_hash:
            raise ValueError(f"{approval_id} is for other arguments than the ones you saw")
        run = runs.get(conn, row["run_id"])
        if row["expires_at"] and clock.now(conn, run.session_id) > row["expires_at"]:
            conn.execute("UPDATE approval SET state = 'expired' WHERE id = ?", (approval_id,))
            state = "expired"
        else:
            choices = DECISIONS[row["kind"]]
            if decision not in choices:
                raise ValueError(f"say one of: {', '.join(choices)}")
            state = choices[decision]
            conn.execute(
                "UPDATE approval SET state = ?, decided_by = ?, answer = ? WHERE id = ?",
                (state, by, answer, approval_id),
            )
        words = {
            "approved": f"APPROVED {approval_id}: {row['shown']} The owner said yes to exactly this.",
            "denied": f"REFUSED {approval_id}: {row['shown']} The owner said no.",
            "expired": f"EXPIRED {approval_id}: {row['shown']} The answer came too late.",
            "answered": f"OWNER ANSWER to {approval_id} ({row['shown']}): {answer}",
        }.get(state)
        if words:  # the outcome of an unknown call goes to the journal instead, by the worker
            tell(conn, run.id, "approval", words, "owner" if state == "answered" else "system")
        events.emit(
            conn,
            run.session_id,
            "approval.decided",
            f"{approval_id}: {state}" + (f" ({answer})" if answer else ""),
            run_id=run.id,
            step=run.step,
            actor=by,
            payload={"id": approval_id, "state": state},
        )
        if run.state == "needs_you" and not waiting(conn, run.id):
            runs.change(conn, run, state="ready", wait_reason=None)
    return {"id": approval_id, "state": state}


def tell(conn: sqlite3.Connection, run_id: str, kind: str, text: str, trust: str = "system") -> None:
    """Leave words for the run. It gets them at its next step."""
    with tx(conn):
        conn.execute(
            "INSERT INTO inbound(id, run_id, kind, text, trust, at) VALUES (?, ?, ?, ?, ?, ?)",
            (new_id(conn, "in"), run_id, kind, text, trust, clock.now(conn, runs.get(conn, run_id).session_id)),
        )


def for_run(conn: sqlite3.Connection, run_id: str) -> list[dict[str, Any]]:
    rows = conn.execute("SELECT * FROM approval WHERE run_id = ? ORDER BY rowid", (run_id,))
    return [{**dict(row), "args": blobs.get_json(conn, row["args_ref"])} for row in rows]


def spend_outcome(conn: sqlite3.Connection, run_id: str, op_id: str) -> None:
    conn.execute(
        "UPDATE approval SET state = 'used' WHERE run_id = ? AND op_id = ? AND state = 'not_landed'", (run_id, op_id)
    )


def outcome_answer(conn: sqlite3.Connection, run_id: str, op_id: str) -> str | None:
    row = conn.execute(
        "SELECT state FROM approval WHERE run_id = ? AND op_id = ? AND kind = 'outcome' ORDER BY rowid DESC",
        (run_id, op_id),
    ).fetchone()
    return row["state"] if row else None


def waiting(conn: sqlite3.Connection, run_id: str) -> bool:
    """Is a question of this run still open?"""
    return conn.execute("SELECT 1 FROM approval WHERE run_id = ? AND state = 'open'", (run_id,)).fetchone() is not None
