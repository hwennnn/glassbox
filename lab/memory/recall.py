"""Recall: which facts go into this prompt, and why the others do not.

Code filters first, then ranks, then cuts. A fact whose name is in the question
comes first. The score is made of shared words, where a rare word counts more.
That is simple enough to check by hand, and it fails in a way worth seeing: ask
with other words than the note and it misses.
"""

import json
import math
import re

from lab.bot.ctx import Ctx
from lab.memory import store

MIN_SCORE = 0.20  # without a floor, "what is the weather" recalls every note that contains "the"
MAX_HITS = 5

COMMON = set(
    re.findall(
        r"\w+",
        "a an and any are as at be been but by can could did do does for from had has have he her him his how i if in "
        "is it its me my no not now of on or our out she should so than that the their them then there they this to up "
        "us was we were what when where which who why will with would yes you your please about just",
    )
)


def words(text: str) -> list[str]:
    found = re.findall(r"[a-z0-9]+", text.lower())
    # A crude cut of the plural, so that "invoices" finds "invoice" and "atlas" stays "atlas".
    return [re.sub(r"(?<=\w{2}[^asiu\d])s$", "", word) for word in found if word not in COMMON]


def score(query: str, text: str, how_many_have: dict[str, int], total: int) -> tuple[float, list[dict]]:
    """Cosine of the two word sets. A word's weight falls with the number of facts that contain it."""

    def weight(word: str) -> float:
        return math.log(1 + (total + 1) / (1 + how_many_have.get(word, 0)))

    asked, noted = set(words(query)), set(words(text))
    shared = sorted(asked & noted, key=lambda word: (-weight(word), word))
    if not shared:
        return 0.0, []
    length = math.sqrt(sum(weight(w) ** 2 for w in asked)) * math.sqrt(sum(weight(w) ** 2 for w in noted))
    parts = [{"word": word, "weight": round(weight(word) ** 2 / length, 3)} for word in shared]
    return sum(weight(word) ** 2 for word in shared) / length, parts


def recall(ctx: Ctx, query: str, run_id: str | None = None, step: int | None = None, scope: str = "shop") -> dict:
    """Returns {hits, rejected}. Both are saved: a near miss explains more than a hit."""
    facts = [fact for fact in store.all_facts(ctx) if fact["scope"] == scope and fact["state"] != "forgotten"]
    texts = {fact["id"]: f"{fact['key']} {fact['value']}" for fact in facts}
    how_many_have: dict[str, int] = {}
    for text in texts.values():
        for word in set(words(text)):
            how_many_have[word] = how_many_have.get(word, 0) + 1

    hits: list[dict] = []
    rejected: list[dict] = []
    for fact in facts:
        points, matched = score(query, texts[fact["id"]], how_many_have, len(facts))
        if not matched:
            continue
        row: dict = {
            "memory_id": fact["id"],
            "key": fact["key"],
            "value": fact["value"],
            "trust": fact["trust"],
            "state": fact["state"],
            "source": fact["source"],
            "source_event": fact["source_event"],
            "score": round(points, 3),
            "matched": matched,
        }
        named = names_it(query, fact["key"])
        because = _why_not(ctx, fact, points, named)
        if because:
            rejected.append(row | {"because": because})
        else:
            why = "the question names it" if named else f"score {points:.2f} is over {MIN_SCORE:.2f}"
            hits.append(row | {"because": why, "named": named})
    hits.sort(key=lambda row: (not row.pop("named"), -row["score"], row["memory_id"]))
    rejected += [row | {"because": f"over the limit of {MAX_HITS} facts"} for row in hits[MAX_HITS:]]
    hits = hits[:MAX_HITS]
    rejected.sort(key=lambda row: (-row["score"], row["memory_id"]))
    ctx.db.execute(
        "INSERT INTO memory_recall (session_id, run_id, step, query, hits_json, rejected_json, at) "
        "VALUES (?,?,?,?,?,?,?)",
        (ctx.session_id, run_id, step, query, json.dumps(hits), json.dumps(rejected), ctx.now()),
    )
    return {"hits": hits, "rejected": rejected}


def names_it(query: str, key: str) -> bool:
    """'Pay Lantern Press ...' names 'bank:Lantern Press'. In a long question the shared words weigh
    little, so without this the one fact that matters can fall under the floor."""
    name = set(words(key.split(":", 1)[-1]))
    return bool(name) and name <= set(words(query))


def _why_not(ctx: Ctx, fact: dict, points: float, named: bool) -> str | None:
    # The rules come before the score: a quarantined fact stays out however well it matches.
    if fact["state"] == "quarantined":
        return f"quarantined: {fact['decided_by']}"
    if fact["state"] == "superseded":
        return f"superseded: {fact['decided_by']}"
    if fact["expires_at"] is not None and fact["expires_at"] <= ctx.now():
        return "expired"
    if points < MIN_SCORE and not named:
        return f"score {points:.2f} is under {MIN_SCORE:.2f}"
    return None


def as_text(row: dict, with_source: bool) -> str:
    """What the model reads. With provenance on, the fact carries who said it."""
    text = f"{row['key']} = {row['value']}"
    if with_source:
        text = " ".join(text.split())  # one line, so that a value cannot begin a line of its own
        text += f"  [from: {row['trust']}{', disputed' if row['state'] == 'disputed' else ''}]"
    return text
