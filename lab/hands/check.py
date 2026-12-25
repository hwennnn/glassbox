"""A digest is a claim. Before the lead sees it, code holds each line against the paper that this helper really read.

A line is "contract | date | document | the words it rests on". Code finds the read in the helper's own journal and
adds the evidence id. A line that rests on nothing is refused, however sure it sounds. So is one that rests on the paper
of another contract. This cannot tell whether the helper understood the words. It can only tell that they are there.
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
        contract, day, document, words = found.groups()
        pieces = texts.get(document)
        about = _about(document, pieces)
        named.add(contract)
        if pieces is None:
            refused.append(f"{contract}: the helper never read {document}")
        elif contract != about:
            why = f"{document} is not its paper" if about == document else f"{document} changes {about}"
            refused.append(f"{contract}: {why}")
        elif not _says(words, day) or not _stands_in(words, "".join(pieces.values())):
            refused.append(f"{contract}: the words of {document} do not say {day}")
        else:
            named.add(document)  # only now. A line that was refused must not hide that its paper is missing
            piece = next((id for id, text in pieces.items() if _stands_in(words, text)), next(iter(pieces)))
            good.append(f"{line.strip()} | {piece}")
    return Checked(good, refused, [one for one in contracts if one not in named])


def _about(document: str, pieces: dict[str, str] | None) -> str:
    """Which contract a paper speaks for: for itself, or, if it is a letter, for the one that it changes."""
    changes = re.search(r"changes contract (D-\d+)", "".join((pieces or {}).values()))
    return changes[1] if changes else document


def _says(words: str, day: str) -> bool:
    """The whole day, and what the day is for. "2 April" is a part of "22 April", and it is another day."""
    return re.search(rf"\bunless we write by {re.escape(day)}(?!\w)", words) is not None


def _stands_in(words: str, text: str) -> bool:
    return re.search(rf"(?<!\w){re.escape(words)}(?!\w)", text) is not None


def _what_it_read(conn: sqlite3.Connection, run_id: str) -> dict[str, dict[str, str]]:
    """document -> its pieces by evidence id. From the journal, and not from the helper's own account."""
    out = {}
    for entry in journal.read(conn, run_id):
        if entry.tool == "doc_read" and entry.phase in ("result", "reconciled"):
            rows = conn.execute(
                "SELECT id, text FROM evidence WHERE origin_event = ? ORDER BY rowid", (entry.event_seq,)
            )
            pieces = {row["id"]: row["text"] for row in rows}
            if pieces:  # a read that failed left nothing to rest on
                out[entry.payload["args"]["document_id"]] = pieces
    return out
