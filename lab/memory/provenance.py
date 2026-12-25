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

# Facts that send money or change rules. Here a guess of the model is not enough either.
MONEY = {"bank", "iban", "account", "pay_to"}
# What the bot may do, and up to where. Only the owner sets that; not even our own tools do.
LIMITS = {"limit", "limits", "policy", "rule", "rules", "budget", "maximum", "allowed", "approval", "permission"}

SECRET = re.compile(r"(sk-[\w-]{8,}|api[_ -]?key\s*[:=]\s*\S+|password\s*[:=]\s*\S+|-----BEGIN)", re.IGNORECASE)


def kind(key: str) -> str:
    """'bank:Atlas Paper' is a fact of the kind 'bank'."""
    return key.split(":", 1)[0]


def _is_about(key: str, words: set[str]) -> bool:
    """The key is the model's own wording, so 'payment limit' must count as much as 'limit:payment'."""
    return kind(key) in words or bool(words & set(re.findall(r"[a-z]+", key.lower())))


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
    if trust == "untrusted":
        # Not only for accounts. A list of dangerous keys would always miss one, and the model picks the key.
        return "quarantined", "held apart: a stranger said this, and only the owner can take it in", None
    if trust != "owner" and _is_about(key, LIMITS):
        return "quarantined", f"held apart: only the owner sets '{key}', and this is from: {trust}", None
    if trust == "model" and _is_about(key, MONEY):
        return "quarantined", "held apart: the owner never said this about that name", None
    if old is None:
        return "active", "first value for this key", None
    new_rank, old_rank = rank(key, trust), rank(key, old["trust"])
    if new_rank > old_rank:
        return "active", f"replaces the old value: {trust} outranks {old['trust']} here", "superseded"
    if new_rank < old_rank:
        return "disputed", f"does not replace the old value: {old['trust']} outranks {trust} here", None
    if value == old["value"]:
        return "superseded", "says the same as the fact we have", None
    if trust == "owner":
        return (
            "active",
            "replaces the old value: the owner may change their mind, and the newer word counts",
            "superseded",
        )
    return "disputed", f"two {trust} sources disagree; ask, do not guess", "disputed"


def where_from(ctx: Ctx, key: str, value: str, old: dict | None = None) -> tuple[str, str, int | None]:
    """Who said that THIS name has THIS value? Looked up in what really came in, never asked of the model.

    A model that read "our account is now X" will happily say the owner told it.
    So we search the mail and the tool results of this session. For the owner and
    our tools the name and the value must stand in one sentence: an account the
    owner once gave for one supplier says nothing about another. For a stranger
    the value alone is enough. If nobody said it, the model put it together, and
    that is its own kind of trust.
    """
    about, needle = flat(key.split(":", 1)[-1]), flat(value)
    found: list[tuple[str, str, int | None]] = []
    for mail in ctx.rows("SELECT * FROM mail WHERE session_id=? ORDER BY rowid", ctx.session_id):
        found.append((mail["trust"], f"{mail['from_addr']}: {ctx.get(mail['body_ref'])}", mail["origin_event"]))
    pieces = ctx.rows(
        "SELECT e.* FROM evidence e JOIN run r ON r.id=e.run_id WHERE r.session_id=? ORDER BY e.rowid", ctx.session_id
    )
    for piece in pieces:
        trust = piece["trust"] if piece["trust"] in RANK else "tool"
        found.append((trust, f"{piece['source']}: {piece['text']}", piece["origin_event"]))
    for trust in ("owner", "tool"):
        for one, source, event in reversed(found):  # the newest word first
            if one == trust and _says(source, about, needle) and not _taken_back(trust, value, event, old):
                return trust, source[:300], event
    for one, source, event in reversed(found):
        if one == "untrusted" and needle and needle in flat(source):
            return one, source[:300], event
    return "model", "nobody said this; the model did", None


def _says(text: str, about: str, value: str) -> bool:
    """One sentence, or one row of a table, that has both. A question or a "not" is no statement."""
    for sentence in re.split(r"(?<=[.!?;])\s+|\n", text):
        words = flat(sentence)
        denied = sentence.rstrip().endswith("?") or re.search(r"\b(not|never|no longer)\b|n't", sentence.lower())
        if value and about in words and value in words and not denied:
            return True
    return False


def _taken_back(trust: str, value: str, event: int | None, old: dict | None) -> bool:
    """The owner said this once and then said something newer. An old word must not come back as a new one."""
    if trust != "owner" or not old or old["trust"] != "owner" or old["value"] == value:
        return False
    return (event or 0) <= (old["source_event"] or 0)


def flat(text: str) -> str:
    """Spaces and capitals do not make another account number."""
    return re.sub(r"\s+", "", text).lower()
