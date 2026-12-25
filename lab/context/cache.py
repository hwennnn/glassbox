"""The provider's prompt cache, simulated: exact prefixes, a lifetime, and three prices.

An entry stands for "everything from the first byte to the end of this block". A call reads the longest
prefix that is still held, and writes the rest up to the tail. Reading keeps an entry alive.
"""

import hashlib
import sqlite3
from dataclasses import dataclass
from typing import Any

from lab.context.assemble import TAIL, Block


@dataclass(frozen=True)
class CachePlan:
    marks: list[str]  # read | write | none, for each block
    prefixes: list[str]  # hash of everything up to and with each block
    broke_at: int | None  # block number, from 1
    broke_why: str | None
    cached: int
    written: int
    plain: int

    def cost(self, cfg: dict[str, Any], output: int) -> float:
        return price(cfg, plain=self.plain, written=self.written, cached=self.cached, output=output)


def price(cfg: dict[str, Any], *, plain: int, written: int, cached: int, output: int) -> float:
    units = plain + written * cfg["price_cache_write"] + cached * cfg["price_cache_read"] + output * cfg["price_output"]
    return units * cfg["price_per_million"] / 1_000_000


def prices(cfg: dict[str, Any]) -> dict[str, float]:
    """Dollars for one million tokens, by how the cache takes them: read from it, written to it, or neither."""
    base = cfg["price_per_million"]
    read, written = base * cfg["price_cache_read"], base * cfg["price_cache_write"]
    return {"none": base, "read": read, "write": written, "out": base * cfg["price_output"]}


def plan(
    conn: sqlite3.Connection,
    space: str,
    blocks: list[Block],
    before: list[sqlite3.Row],
    cfg: dict[str, Any],
    now: float,
) -> CachePlan:
    """What this call would read and write. `space` keeps sessions apart, so each one starts cold."""
    prefixes, running = [], hashlib.sha256(space.encode())
    for block in blocks:
        running.update(block.bytes.encode())
        prefixes.append(running.hexdigest())
    held = {
        row["prefix_hash"]
        for row in conn.execute("SELECT prefix_hash FROM cache_entry WHERE model = ? AND expires_at > ?", (space, now))
    }
    # The longest held prefix counts, and everything in front of it is part of it.
    reach = max((i for i, prefix in enumerate(prefixes) if prefix in held), default=-1)
    # The tail differs next time, so writing it would be paid for and never read.
    stable = sum(1 for block in blocks if block.layer not in TAIL)
    tokens = [block.tokens for block in blocks]
    if sum(tokens[:stable]) < cfg["cache_min_tokens"]:
        stable = 0
    marks = ["read" if i <= reach else "write" if i < stable else "none" for i in range(len(blocks))]
    broke_at, why = _broke(blocks, before, reach)
    return CachePlan(
        marks,
        prefixes,
        broke_at,
        why,
        cached=sum(t for t, m in zip(tokens, marks, strict=True) if m == "read"),
        written=sum(t for t, m in zip(tokens, marks, strict=True) if m == "write"),
        plain=sum(t for t, m in zip(tokens, marks, strict=True) if m == "none"),
    )


def keep(conn: sqlite3.Connection, space: str, plan: CachePlan, seconds: float, now: float) -> None:
    """After the answer: what was written is now held, and what was read lives on."""
    for prefix, mark in zip(plan.prefixes, plan.marks, strict=True):
        if mark != "none":
            conn.execute("INSERT OR REPLACE INTO cache_entry VALUES (?, ?, ?)", (space, prefix, now + seconds))


def _broke(blocks: list[Block], before: list[sqlite3.Row], reach: int) -> tuple[int | None, str | None]:
    """The first block that differs from the last call, counting only blocks that should have stayed."""
    old = [row for row in before if row["layer"] not in TAIL]
    for i, row in enumerate(old):
        if i >= len(blocks):
            return i + 1, f"“{row['title']}” is gone"
        if blocks[i].layer != row["layer"] or _sha(blocks[i]) != row["sha"]:
            if blocks[i].layer == "summary":
                return i + 1, "a summary took the place of older turns. This happens once per compaction"
            if blocks[i].title == row["title"]:
                return i + 1, f"“{row['title']}” changed, so everything after it is paid for again"
            return i + 1, f"“{row['title']}” was here, now it is “{blocks[i].title}”"
    if old and reach < 0:
        return 1, "the same bytes, but the entry ran out while the run was away"
    return None, None


def _sha(block: Block) -> str:
    return hashlib.sha256(block.text.encode()).hexdigest()


def changed(block: Block, before: list[sqlite3.Row]) -> str:
    """same | edited | new, against the last call."""
    if any(row["sha"] == _sha(block) and row["layer"] == block.layer for row in before):
        return "same"
    return "edited" if any(row["title"] == block.title and row["layer"] == block.layer for row in before) else "new"
