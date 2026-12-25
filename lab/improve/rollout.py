"""Config versions, a canary, and the way back.

A version is never edited. Which version is live is a pointer, so going back is
moving the pointer. That undoes the version. It does not undo what runs did
while it was live, and the app lists those things.
"""

import hashlib
import json
from typing import Any

from lab.bot.ctx import Ctx, Refused
from lab.config import DEFAULTS

FIRST = "v1"
# A change may only touch how the agent behaves. The cases, the judge and the gate are not in reach.
MAY_CHANGE = {
    "extra_rules",
    "ask_over",
    "deny_over",
    "retry_max",
    "idle_limit",
    "nudge_limit",
    "compact_at",
    "keep_steps",
}
# These stop something. A higher number stops it later, or not at all.
GUARDS = {"ask_over", "deny_over", "retry_max", "idle_limit", "nudge_limit"}


def ensure_first(ctx: Ctx) -> None:
    with ctx.tx():
        ctx.db.execute(
            "INSERT OR IGNORE INTO config (version, body_json, state, created_at) VALUES (?,'{}','live',?)",
            (FIRST, ctx.now()),
        )
        if not ctx.row("SELECT 1 FROM config_share WHERE share > 0"):
            ctx.db.execute("INSERT OR REPLACE INTO config_share (version, share) VALUES (?, 1)", (FIRST,))


def body(ctx: Ctx, version: str) -> dict[str, Any]:
    row = ctx.row("SELECT body_json FROM config WHERE version=?", version)
    if row is None:
        raise Refused(f"there is no version {version}")
    return json.loads(row["body_json"])


def differences(ctx: Ctx, old_version: str, new_version: str) -> list[dict[str, Any]]:
    """Every difference between two versions as they are saved, whatever the change said about itself.

    effect: 'weaker' (a guard stops less, or a rule is gone), 'rule' (the cases try it), 'not tried' (they do not)
    """
    old, new = (DEFAULTS | body(ctx, version) for version in (old_version, new_version))
    found: list[dict[str, Any]] = []
    for name in sorted(old.keys() | new.keys()):
        before, after = old.get(name), new.get(name)
        if name == "extra_rules":
            had, has = str(before or "").splitlines(), str(after or "").splitlines()
            found += [
                {"name": "a rule", "old": f'"{r}"', "new": "nothing", "effect": "weaker"} for r in had if r not in has
            ]
            found += [{"name": "a rule", "old": None, "new": r, "effect": "rule"} for r in has if r not in had]
        elif before != after:
            found.append({"name": name, "old": before, "new": after, "effect": _effect(name, before, after)})
    return found


def _effect(name: str, before: Any, after: Any) -> str:
    if name not in GUARDS:
        return "not tried"
    a_number = isinstance(after, int | float) and not isinstance(after, bool)
    return "not tried" if a_number and after <= before else "weaker"


def live(ctx: Ctx) -> str:
    row = ctx.row("SELECT version FROM config WHERE state='live'")
    return row["version"] if row else FIRST


def new_version(ctx: Ctx, base: str, change: dict[str, Any], candidate_id: str) -> str:
    """The base plus one change, as a new row. The base stays as it is."""
    outside = set(change) - MAY_CHANGE
    if outside:
        raise Refused(f"a change may not touch {', '.join(sorted(outside))}")
    with ctx.tx():
        old = body(ctx, base)
        new = old | change
        if "extra_rules" in change and old.get("extra_rules"):
            new["extra_rules"] = old["extra_rules"] + "\n" + change["extra_rules"]
        number = len(ctx.rows("SELECT 1 FROM config")) + 1
        version = f"v{number}"
        ctx.db.execute(
            "INSERT INTO config (version, body_json, state, created_at) VALUES (?,?,'draft',?)",
            (version, json.dumps(new), ctx.now()),
        )
        ctx.db.execute(
            "INSERT INTO config_share (version, share, from_candidate) VALUES (?,0,?)", (version, candidate_id)
        )
    return version


def pick(ctx: Ctx, run_key: str) -> str:
    """Which version a new run gets. The same run always gets the same one, and keeps it to its end."""
    canary = ctx.row(
        "SELECT c.version, s.share FROM config c JOIN config_share s USING (version) WHERE c.state='canary'"
    )
    if canary:
        # A hash and not a dice roll: a restart must not move a run from one version to the other.
        place = int(hashlib.sha256(run_key.encode()).hexdigest()[:8], 16) / 0xFFFFFFFF
        if place < canary["share"]:
            return canary["version"]
    return live(ctx)


def _candidate(ctx: Ctx, candidate_id: str) -> dict[str, Any]:
    row = ctx.row("SELECT * FROM candidate WHERE id=?", candidate_id)
    if row is None:
        raise Refused(f"there is no {candidate_id}")
    return row


def _note(ctx: Ctx, action: str, old: str, new: str, why: str, not_undone: list[str] | None = None) -> None:
    ctx.db.execute(
        "INSERT INTO rollout (action, from_version, to_version, why, not_undone_json, at) VALUES (?,?,?,?,?,?)",
        (action, old, new, why, json.dumps(not_undone or []), ctx.now()),
    )
    ctx.emit("rollout." + action, "improve", f"{old} -> {new}: {why}", {"not_undone": not_undone or []})


def canary(ctx: Ctx, candidate_id: str, share: float) -> None:
    """A small part of new runs gets the new version. Frozen cases cannot hold what nobody thought of."""
    candidate = _candidate(ctx, candidate_id)
    if candidate["state"] != "passed":
        raise Refused(
            f"{candidate_id} is '{candidate['state']}'; only a change that passed the gate may go to real runs"
        )
    if not 0 < share <= 0.5:
        raise Refused("a canary gets more than nothing and at most half")
    if candidate["base"] != live(ctx):
        # Something else went live since. This version does not have it, and would take it away again.
        raise Refused(
            f"{candidate_id} was judged against {candidate['base']}, and {live(ctx)} is live now: judge it again"
        )
    with ctx.tx():
        if ctx.row("SELECT 1 FROM config WHERE state='canary'"):
            raise Refused("one canary at a time, or nobody can tell which change did it")
        old, new = live(ctx), candidate["version"]
        ctx.db.execute("UPDATE config SET state='canary' WHERE version=?", (new,))
        ctx.db.execute("UPDATE config_share SET share=? WHERE version=?", (share, new))
        ctx.db.execute("UPDATE config_share SET share=? WHERE version=?", (1 - share, old))
        ctx.db.execute("UPDATE candidate SET state='canary' WHERE id=?", (candidate_id,))
        _note(ctx, "canary", old, new, f"{candidate['title']}: {share:.0%} of new runs")


def go_live(ctx: Ctx, candidate_id: str) -> None:
    candidate = _candidate(ctx, candidate_id)
    if candidate["state"] != "canary":
        raise Refused(f"{candidate_id} is '{candidate['state']}'; it goes live from a canary")
    with ctx.tx():
        old, new = live(ctx), candidate["version"]
        ctx.db.execute("UPDATE config SET state='retired' WHERE version=?", (old,))
        ctx.db.execute("UPDATE config SET state='live' WHERE version=?", (new,))
        ctx.db.execute("UPDATE config_share SET share=0 WHERE version=?", (old,))
        ctx.db.execute("UPDATE config_share SET share=1 WHERE version=?", (new,))
        ctx.db.execute("UPDATE candidate SET state='replaced' WHERE state='live'")
        ctx.db.execute("UPDATE candidate SET state='live' WHERE id=?", (candidate_id,))
        _note(ctx, "live", old, new, candidate["title"])


def roll_back(ctx: Ctx, why: str) -> str:
    """Take back the newest change: a canary if there is one, else what is live. Returns the version now live."""
    with ctx.tx():
        candidate = ctx.row(
            "SELECT * FROM candidate WHERE state IN ('canary','live') ORDER BY state='canary' DESC, rowid DESC LIMIT 1"
        )
        if candidate is None:
            raise Refused("there is nothing to roll back")
        bad = candidate["version"]
        # Back to what really was live, and not to what the change was made from. Next to a canary it still is.
        good = live(ctx) if candidate["state"] == "canary" else _live_before(ctx, bad)
        ctx.db.execute("UPDATE config SET state='retired' WHERE version=?", (bad,))
        ctx.db.execute("UPDATE config SET state='live' WHERE version=?", (good,))
        ctx.db.execute("UPDATE config_share SET share=0")
        ctx.db.execute("UPDATE config_share SET share=1 WHERE version=?", (good,))
        ctx.db.execute("UPDATE candidate SET state='rolled_back' WHERE id=?", (candidate["id"],))
        ctx.db.execute("UPDATE candidate SET state='live' WHERE version=? AND state='replaced'", (good,))
        _note(ctx, "rollback", bad, good, why, not_undone(ctx, bad))
    return good


def _live_before(ctx: Ctx, version: str) -> str:
    row = ctx.row("SELECT from_version FROM rollout WHERE action='live' AND to_version=? ORDER BY id DESC", version)
    return row["from_version"] if row else FIRST


def not_undone(ctx: Ctx, version: str) -> list[str]:
    """What runs of this version did to the world and to memory. A pointer cannot call back a payment."""
    done = ctx.rows(
        "SELECT r.id AS run, j.tool, COUNT(DISTINCT j.op_id) AS times FROM run r JOIN journal j ON j.run_id=r.id "
        "WHERE r.config_version=? AND j.kind='tool' AND j.phase IN ('result','reconciled') "
        "AND EXISTS (SELECT 1 FROM journal i WHERE i.run_id=j.run_id AND i.op_id=j.op_id AND i.phase='intent') "
        "GROUP BY r.id, j.tool ORDER BY r.rowid, j.tool",
        version,
    )
    lines = [f"{row['run']}: {row['tool']} x{row['times']}" for row in done]
    facts = ctx.rows(
        "SELECT m.id, m.key FROM memory m JOIN event e ON e.seq=m.source_event JOIN run r ON r.id=e.run_id "
        "WHERE r.config_version=? AND m.state='active'",
        version,
    )
    return lines + [f"memory {row['id']}: {row['key']}" for row in facts]
