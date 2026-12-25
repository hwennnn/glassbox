"""GET /api/runs/:id/trace: the spans of one run, the holes between them, and the sums."""

import sqlite3
from typing import Any

from lab.traces import spans, titles
from lab.traces.spans import Span

# Why nothing ran, by the line that covers the hole. The first that fits is the reason.
WHY = {"slept": "asleep", "asked": "person", "took_over": "no_worker", "kill_switch": "stopped"}
WORDS = {
    "asleep": "asleep",
    "person": "waiting for you",
    "no_worker": "nobody drove it: the lease of the lost worker had to run out first",
    "stopped": "the kill switch was on",
    "paused": "paused",
}


def of_run(conn: sqlite3.Connection, run_id: str) -> dict[str, Any]:
    run, found = spans.of_run(conn, run_id)
    steps = [s for s in found if s.name == "step"]
    begin = found[0].start if found else run.created_at
    end = max((s.end if s.end is not None else s.start for s in found), default=begin)
    work = _union([(s.start, s.end if s.end is not None else end) for s in steps])
    tokens = {key: sum((s.tokens or {})[key] for s in steps if s.tokens) for key in ("in", "cached", "written", "out")}
    modes = conn.execute("SELECT DISTINCT mode FROM model_call WHERE run_id = ?", (run_id,)).fetchall()
    return {
        "run_id": run.id,
        "session_id": run.session_id,
        "goal": run.goal,
        "state": run.state,
        "forked_from": {"run_id": run.parent_run_id, "step": run.forked_at_step} if run.parent_run_id else None,
        "start": begin,
        "end": end,
        "totals": {
            "steps": len({s.step for s in steps}),
            "working": round(sum(b - a for a, b in work), 3),
            "elapsed": round(end - begin, 3),
            "cost": round(sum(s.cost for s in steps), 6),
            "tokens": tokens,
            "cached_share": round(tokens["cached"] / tokens["in"], 4) if tokens["in"] else None,
            "workers": len({s.worker for s in steps}),
        },
        "gaps": gaps(work, found),
        "spans": [s.as_json() for s in found],
        "note": "Times are simulated, except real_ms."
        + (" The model is simulated too." if [m["mode"] for m in modes] == ["sim"] else ""),
    }


def gaps(work: list[tuple[float, float]], found: list[Span]) -> list[dict[str, Any]]:
    """The holes between the steps. An axis that draws three days of sleep to scale shows nothing else."""
    out = []
    for (_, start), (end, _) in zip(work, work[1:], strict=False):
        covering = [s for s in found if s.name in WHY and s.start <= end and (s.end is None or s.end >= start)]
        why = next((WHY[name] for name in WHY for s in covering if s.name == name), "paused")
        out.append(
            {"from": start, "to": end, "seconds": round(end - start, 3), "why": why,
             "words": f"{titles.span_of(end - start)} {WORDS[why]}"}
        )  # fmt: skip
    return out


def _union(pieces: list[tuple[float, float]]) -> list[tuple[float, float]]:
    """Two workers can overlap: one that was frozen, and the one that took over. Their time counts once."""
    out: list[tuple[float, float]] = []
    for start, end in sorted(pieces):
        if out and start <= out[-1][1]:
            out[-1] = (out[-1][0], max(out[-1][1], end))
        else:
            out.append((start, end))
    return out
