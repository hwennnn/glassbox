"""The full history stays readable: everything read or done is kept in pieces and can be searched.

Two rankings are joined. Words find exact ids such as INV-204. Letter groups find near spellings; they
stand in for the embeddings a real system would use, and are much worse at meaning.
"""

import math
import re
import sqlite3
from collections import Counter
from typing import Any

from lab.db import new_id

CHUNK = 700


def save(conn: sqlite3.Connection, run_id: str, source: str, text: str, trust: str, event: int | None) -> list[str]:
    ids = []
    for number, start in enumerate(range(0, max(len(text), 1), CHUNK)):
        evidence_id = new_id(conn, "E")
        conn.execute(
            "INSERT INTO evidence(id, run_id, source, chunk_no, text, trust, origin_event)"
            " VALUES (?, ?, ?, ?, ?, ?, ?)",
            (evidence_id, run_id, source, number, text[start : start + CHUNK], trust, event),
        )
        ids.append(evidence_id)
    return ids


def search(conn: sqlite3.Connection, run_id: str, query: str, limit: int = 3) -> list[dict[str, Any]]:
    rows = [dict(row) for row in conn.execute("SELECT * FROM evidence WHERE run_id = ? ORDER BY rowid", (run_id,))]
    by_words = _ranked(rows, query, _words)
    by_letters = _ranked(rows, query, _letters)
    score: dict[str, float] = {}
    for ranking in (by_words, by_letters):
        for rank, row in enumerate(ranking):
            # Only the rank counts, because the two scores cannot be compared.
            score[row["id"]] = score.get(row["id"], 0) + 1 / (60 + rank)
    best = sorted((row for row in rows if row["id"] in score), key=lambda row: -score[row["id"]])
    return best[:limit]


def _ranked(rows: list[dict[str, Any]], query: str, parts: Any) -> list[dict[str, Any]]:
    wanted = set(parts(query))
    counts = [Counter(parts(row["text"])) for row in rows]
    # A part that is everywhere says little; one that is rare says much.
    weight = {part: math.log(1 + len(rows) / (1 + sum(part in c for c in counts))) for part in wanted}
    # One occurrence counts 1; ten count little more than two.
    scored = [
        (sum(weight[p] * 2.5 * c[p] / (c[p] + 1.5) for p in wanted), row) for c, row in zip(counts, rows, strict=True)
    ]
    # A row that shares only a third of the question is not an answer to it.
    scored = [pair for pair in scored if pair[0] > 0.3 * sum(weight.values())]
    return [row for _, row in sorted(scored, key=lambda pair: -pair[0])]


def _words(text: str) -> list[str]:
    return re.findall(r"[a-z0-9]+(?:-[0-9]+)?", text.lower())


def _letters(text: str) -> list[str]:
    flat = re.sub(r"[^a-z0-9]+", " ", text.lower())
    return [flat[i : i + 3] for i in range(len(flat) - 2)]
