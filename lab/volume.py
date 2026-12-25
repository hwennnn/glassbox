"""The agent's disk: a plain directory that can be copied, put away and cloned.

A copy here is a copy of files. A real machine snapshot also holds memory and running processes; this
one does not, and the app says so. What both have in common is the point: a copy knows the world only
up to the moment it was made. When it disagrees with the journal, the journal wins.
"""

import json
import shutil
import sqlite3
from pathlib import Path
from typing import Any

from lab import clock, events, journal, paths
from lab.db import new_id, tx

HONEST = "A copy of the files only. It holds no memory and no running processes, as a machine snapshot would."


def files_dir(run_id: str) -> Path:
    path = paths.volume_dir(run_id) / "files"
    path.mkdir(parents=True, exist_ok=True)
    return path


def _replace_files(run_id: str, source: Path | None) -> None:
    shutil.rmtree(files_dir(run_id))
    if source:
        shutil.copytree(source, files_dir(run_id), dirs_exist_ok=True)


def _inside(run_id: str, name: str) -> Path:
    base = files_dir(run_id).resolve()
    path = (base / name).resolve()
    if path == base or not path.is_relative_to(base):
        raise ValueError(f"{name or 'an empty name'} is not a file on this disk")
    return path


def read(run_id: str, name: str) -> str | None:
    path = _inside(run_id, name)
    return path.read_text() if path.is_file() else None


def write(run_id: str, name: str, text: str) -> None:
    path = _inside(run_id, name)
    path.parent.mkdir(parents=True, exist_ok=True)
    # Write beside it, then rename, so that a crash leaves the old file or the new one, never half of one.
    temp = path.with_name(path.name + ".tmp")
    temp.write_text(text)
    temp.replace(path)


def append_line(run_id: str, name: str, line: str, op_id: str) -> None:
    old = read(run_id, name) or ""
    if f"# {op_id}\n" not in old:
        write(run_id, name, f"{old}{line}  # {op_id}\n")


def listing(run_id: str) -> list[dict[str, Any]]:
    base = files_dir(run_id)
    return [
        {"path": str(path.relative_to(base)), "size": path.stat().st_size}
        for path in sorted(base.rglob("*"))
        if path.is_file()
    ]


def state(conn: sqlite3.Connection, run_id: str) -> str:
    row = conn.execute("SELECT state FROM volume WHERE run_id = ?", (run_id,)).fetchone()
    return row["state"] if row else "awake"


def set_state(conn: sqlite3.Connection, run_id: str, value: str) -> None:
    conn.execute(
        "INSERT OR REPLACE INTO volume(run_id, state, changed_at) VALUES (?, ?, ?)", (run_id, value, clock.now(conn))
    )


def checkpoints(conn: sqlite3.Connection, run_id: str) -> list[dict[str, Any]]:
    rows = conn.execute("SELECT * FROM volume_checkpoint WHERE run_id = ? ORDER BY rowid", (run_id,))
    return [{**dict(row), "files": json.loads(row["files_json"]), "note": HONEST} for row in rows]


def checkpoint(conn: sqlite3.Connection, session_id: str, run_id: str, step: int, label: str) -> str:
    """Copy the files, and note how much of the journal they have seen."""
    seen = conn.execute("SELECT coalesce(max(seq), 0) AS n FROM journal WHERE run_id = ?", (run_id,)).fetchone()["n"]
    checkpoint_id = new_id(conn, "v")
    # Files first, row after: a crash in between leaves a directory nobody points at, which is harmless.
    shutil.copytree(files_dir(run_id), _copy_dir(run_id, checkpoint_id), dirs_exist_ok=True)
    with tx(conn):
        conn.execute(
            "INSERT INTO volume_checkpoint(id, run_id, label, step, journal_seq, files_json, at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?)",
            (checkpoint_id, run_id, label, step, seen, json.dumps(listing(run_id)), clock.now(conn, session_id)),
        )
        events.emit(
            conn,
            session_id,
            "volume.checkpoint",
            f"Disk copied as {checkpoint_id} ({label}). It has seen the journal up to entry {seen}",
            run_id=run_id,
            step=step,
            payload={"id": checkpoint_id, "journal_seq": seen, "files": listing(run_id)},
        )
    return checkpoint_id


def sleep(conn: sqlite3.Connection, session_id: str, run_id: str, step: int) -> str | None:
    """Copy, then remove the live files. While the run is parked there is nothing left to pay for."""
    if state(conn, run_id) != "awake":
        return None
    checkpoint_id = checkpoint(conn, session_id, run_id, step, "before sleep")
    # The word first, then the deed. The other way round, a crash in between leaves an empty disk that is called
    # awake: the next copy would be a copy of nothing, and would claim to know the whole journal.
    set_state(conn, run_id, "asleep")
    shutil.rmtree(files_dir(run_id))
    events.emit(conn, session_id, "volume.sleep", "Disk put away", run_id=run_id, step=step)
    return checkpoint_id


def lose(conn: sqlite3.Connection, session_id: str, run_id: str) -> None:
    """The machine is gone, and with it everything written since the last copy."""
    set_state(conn, run_id, "lost")
    shutil.rmtree(files_dir(run_id))
    events.emit(conn, session_id, "volume.lost", "The disk is gone", run_id=run_id, actor="fault", status="fail")


def wake(conn: sqlite3.Connection, session_id: str, run_id: str, step: int) -> dict[str, Any] | None:
    """Bring the newest copy back, then compare it with the journal and write what it is missing."""
    before = state(conn, run_id)
    if before == "awake":
        return None
    copies = checkpoints(conn, run_id)
    newest = copies[-1] if copies else None
    _replace_files(run_id, _copy_dir(run_id, newest["id"]) if newest else None)
    seen = newest["journal_seq"] if newest else 0
    missing = _write_again(conn, run_id, seen)
    set_state(conn, run_id, "awake")
    last = conn.execute("SELECT coalesce(max(seq), 0) AS n FROM journal WHERE run_id = ?", (run_id,)).fetchone()["n"]
    report = {
        "was": before,
        "copy": newest["id"] if newest else None,
        "copy_has_seen": seen,
        "journal_is_at": last,
        "written_again": missing,
        "winner": "journal",
    }
    words = f"Disk back from {report['copy']}, which knows the journal up to {seen}; the journal is at {last}. "
    words += f"The journal wins: {len(missing)} change(s) written again" if missing else "They agree"
    events.emit(conn, session_id, "volume.wake", words, run_id=run_id, step=step, payload=report)
    return report


def _write_again(conn: sqlite3.Connection, run_id: str, after_seq: int) -> list[str]:
    """Every change to a file is in the journal, so whatever the copy does not know can be done again."""
    done = []
    for entry in journal.read(conn, run_id):
        if entry.seq <= after_seq or entry.kind != "tool" or entry.phase not in journal.CLOSED:
            continue
        if entry.tool == "file_append" and entry.payload["result"]["ok"]:
            append_line(run_id, entry.payload["args"]["path"], entry.payload["args"]["line"], entry.op_id)
            done.append(f"{entry.payload['args']['path']}: line of {entry.op_id}")
        if entry.payload.get("spilled_to"):
            write(run_id, entry.payload["spilled_to"], entry.payload["full_text"])
            done.append(entry.payload["spilled_to"])
    return done


def clone(conn: sqlite3.Connection, run_id: str, to_run: str, at_step: int) -> str | None:
    """Fill another run's disk: the newest copy made before `at_step`, then what its own journal knows more."""
    fitting = [copy for copy in checkpoints(conn, run_id) if copy["step"] < at_step]
    newest = fitting[-1] if fitting else None
    _replace_files(to_run, _copy_dir(run_id, newest["id"]) if newest else None)
    _write_again(conn, to_run, newest["journal_seq"] if newest else 0)
    return newest["id"] if newest else None


def _copy_dir(run_id: str, checkpoint_id: str) -> Path:
    return paths.volume_dir(run_id) / "checkpoints" / checkpoint_id
