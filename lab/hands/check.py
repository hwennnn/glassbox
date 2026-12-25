"""A digest is a claim. Before the lead sees it, code looks whether its words stand in what the helper really read.

A line is "contract | date | document | the words it rests on". Code finds the read in the helper's own journal and
adds the evidence id. A line that rests on nothing is refused, however sure it sounds. This cannot tell whether the
helper understood the words. It can only tell that they are there.
"""

import re
import sqlite3
from dataclasses import dataclass

from lab import journal

LINE = re.compile(r"(D-\d+) \| ([^|]+?) \| (D-\d+) \| (.+)")


@dataclass(frozen=True)
class Checked:
    good: list[str]  # with the evidence id in it
    refused: list[str]  # which contract, and why
    missing: list[str]  # contracts without a line


def digest(conn: sqlite3.Connection, run_id: str, contracts: list[str], lines: list[str]) -> Checked:
    texts = _what_it_read(conn, run_id)
    good, refused, named = [], [], set()
    for line in lines:
        found = LINE.fullmatch(line.strip())
        if found is None:
            refused.append(f"a line that is not in the agreed form: {line[:60]}")
            continue
        contract, date, document, words = found.groups()
        named |= {contract, document}
        pieces = texts.get(document)
        if pieces is None:
            refused.append(f"{contract}: the helper never read {document}")
        elif date not in words or words not in "".join(pieces.values()):
            refused.append(f"{contract}: its words are not in {document}")
        else:
            piece = next((id for id, text in pieces.items() if words in text), next(iter(pieces)))
            good.append(f"{line.strip()} | {piece}")
    return Checked(good, refused, [one for one in contracts if one not in named])


def _what_it_read(conn: sqlite3.Connection, run_id: str) -> dict[str, dict[str, str]]:
    """document -> its pieces by evidence id. From the journal, and not from the helper's own account."""
    out = {}
    for entry in journal.read(conn, run_id):
        if entry.tool == "doc_read" and entry.phase in ("result", "reconciled"):
            rows = conn.execute(
                "SELECT id, text FROM evidence WHERE origin_event = ? ORDER BY rowid", (entry.event_seq,)
            )
            out[entry.payload["args"]["document_id"]] = {row["id"]: row["text"] for row in rows}
    return out
