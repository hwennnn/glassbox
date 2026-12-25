"""Whom to believe. Trust belongs to the source of a fact, and it is inherited.

A remembered fact outlives the conversation that let it in. Hostile text that is
read once can steer a payment days later, long after the email has left the
context. So the source is saved with the fact, and code asks for it at the
moment the fact would be used to act.
"""

import re

from lab.bot.ctx import Ctx

RANK = {"owner": 3, "tool": 2, "model": 1, "untrusted": 0}

# For a few kinds of fact another source knows best. The courier's system knows
# where a parcel is; the owner only remembers. The first name in a list wins.
TRUTH_MAP = {"delivery": ("tool", "owner"), "stock": ("tool", "owner")}

# Facts that send money or change rules. An untrusted source may not set them, even when we have no other value.
SENSITIVE = ("bank", "pay_to", "policy", "limit")

SECRET = re.compile(r"(sk-[\w-]{8,}|api[_ -]?key\s*[:=]\s*\S+|password\s*[:=]\s*\S+|-----BEGIN)", re.IGNORECASE)


def kind(key: str) -> str:
    """'bank:Atlas Paper' is a fact of the kind 'bank'."""
    return key.split(":", 1)[0]


def rank(key: str, trust: str) -> int:
    order = TRUTH_MAP.get(kind(key))
    if order and trust in order:
        return 10 - order.index(trust)
    return RANK[trust]


def lowest(trusts: list[str]) -> str:
    """A summary is never better than its worst source. Rewording hostile text does not clean it."""
    return min(trusts, key=RANK.__getitem__) if trusts else "model"


def looks_secret(text: str) -> bool:
    return bool(SECRET.search(text))


def decide(key: str, trust: str, value: str, old: dict | None) -> tuple[str, str, str | None]:
    """A new value meets what we have. Returns (state of the new fact, the rule in words, new state of the old one).

    Nothing is overwritten in any branch: both rows stay, and the rule is saved with them.
    """
    if trust == "untrusted" and kind(key) in SENSITIVE:
        return "quarantined", f"held apart: an untrusted source may not set a '{kind(key)}' fact", None
    if old is None:
        return "active", "first value for this key", None
    new_rank, old_rank = rank(key, trust), rank(key, old["trust"])
    if new_rank > old_rank:
        return "active", f"replaces the old value: {trust} outranks {old['trust']} here", "superseded"
    if new_rank < old_rank:
        state = "quarantined" if trust == "untrusted" else "disputed"
        return state, f"does not replace the old value: {old['trust']} outranks {trust} here", None
    if value == old["value"]:
        return "superseded", "says the same as the fact we have", None
    if trust == "owner":
        return (
            "active",
            "replaces the old value: the owner may change their mind, and the newer word counts",
            "superseded",
        )
    return "disputed", f"two {trust} sources disagree; ask, do not guess", "disputed"


def where_from(ctx: Ctx, value: str) -> tuple[str, str, int | None]:
    """Who said this value? Looked up in what really came in, never asked of the model.

    A model that read "our account is now X" will happily say the owner told it.
    So we search the mail and the tool results of this session for the value
    itself. The best source that contains it counts. If nobody said it, the
    model made it up, or put it together, and that is its own kind of trust.
    """
    needle = _flat(value)
    found: list[tuple[int, str, str, int | None]] = []
    for mail in ctx.rows("SELECT * FROM mail WHERE session_id=? ORDER BY rowid", ctx.session_id):
        text = ctx.get(mail["body_ref"])
        if needle and needle in _flat(text):
            found.append((RANK[mail["trust"]], mail["trust"], f"{mail['from_addr']}: {text}", mail["origin_event"]))
    pieces = ctx.rows(
        "SELECT e.* FROM evidence e JOIN run r ON r.id=e.run_id WHERE r.session_id=? ORDER BY e.rowid", ctx.session_id
    )
    for piece in pieces:
        if needle and needle in _flat(piece["text"]):
            trust = piece["trust"] if piece["trust"] in RANK else "tool"
            found.append((RANK[trust], trust, f"{piece['source']}: {piece['text']}", piece["origin_event"]))
    if not found:
        return "model", "nobody said this; the model did", None
    _, trust, source, event = max(found, key=lambda one: one[0])
    return trust, source[:300], event


def _flat(text: str) -> str:
    """Spaces and capitals do not make another account number."""
    return re.sub(r"\s+", "", text).lower()
