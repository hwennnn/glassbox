"""Bytes kept under the hash of what they are.

The same bytes are stored once, and a reference can never point at something that was edited later.
Exact prompts, replies and tool results live here; other tables hold only the hash.
"""

import hashlib
import json
import sqlite3
from typing import Any


def canonical(value: Any) -> str:
    """One value, one text: sorted keys, no spare spaces. Hashes and prompt caches depend on this."""
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def hash_of(value: Any) -> str:
    """The hash an approval or an idempotency key is bound to."""
    return hashlib.sha256(canonical(value).encode()).hexdigest()


def put(conn: sqlite3.Connection, data: bytes | str, media: str = "text/plain") -> str:
    raw = data.encode() if isinstance(data, str) else data
    sha = hashlib.sha256(raw).hexdigest()
    conn.execute("INSERT OR IGNORE INTO blob(sha, media, bytes) VALUES (?, ?, ?)", (sha, media, raw))
    return sha


def put_json(conn: sqlite3.Connection, value: Any) -> str:
    return put(conn, canonical(value), "application/json")


def get(conn: sqlite3.Connection, sha: str) -> tuple[str, bytes]:
    row = conn.execute("SELECT media, bytes FROM blob WHERE sha = ?", (sha,)).fetchone()
    if row is None:
        raise KeyError(f"no blob {sha}")
    return row["media"], bytes(row["bytes"])


def get_text(conn: sqlite3.Connection, sha: str) -> str:
    return get(conn, sha)[1].decode()


def get_json(conn: sqlite3.Connection, sha: str) -> Any:
    return json.loads(get(conn, sha)[1])
