"""Trying again, when that makes sense.

- transient: it did not happen, and may work later. Wait and retry, a limited number of times.
- permanent or denied: retrying the same thing is noise. Never.
- ambiguous: it may have happened. This is not a retry question at all; the caller must reconcile.
"""

import random
from collections.abc import Callable
from typing import Any

from lab import clock, events, journal
from lab.heal import breaker
from lab.tools.base import Context, Result, Tool


def backoff(op_id: str, attempt: int) -> float:
    """Full jitter: a random wait below a growing ceiling, so that many callers do not come back together.
    The randomness is seeded by the operation, so a rerun waits the same."""
    return random.Random(f"{op_id}/{attempt}").uniform(0, min(30.0, 0.5 * 2**attempt))


def run(ctx: Context, tool: Tool, once: Callable[[], Result], cfg: dict[str, Any]) -> Result:
    guarded = tool.service is not None and ctx.session.on("circuit_breaker")
    result = Result("never tried", ok=False, error="permanent")
    for attempt in range(1, cfg["retry_max"] + 1):
        _still_ours(ctx)
        if guarded and not breaker.may_call(ctx, tool.service or "", cfg):
            text = f"NOT SENT: the {tool.service} service keeps failing, so calls are held back for a while."
            _note(ctx, tool, attempt, "circuit open: not sent", "skipped")
            return Result(text, ok=False, error="circuit_open")
        result = once()
        _still_ours(ctx)
        if tool.service is not None:
            breaker.record(ctx, tool.service, result.error in ("transient", "ambiguous"), cfg)
        if result.error != "transient":
            return result
        wait = max(backoff(ctx.op_id, attempt), result.data.get("retry_after", 0))
        if attempt < cfg["retry_max"]:
            _note(ctx, tool, attempt, f"{result.text} Try {attempt} failed; waiting {wait:.1f} s", "fail", wait)
            clock.advance(ctx.conn, wait)
    _note(ctx, tool, cfg["retry_max"], "gave up", "fail")
    return Result(f"{result.text} Gave up after {cfg['retry_max']} tries.", ok=False, error="transient")


def _still_ours(ctx: Context) -> None:
    """The breaker and the clock belong to everybody. A worker that lost its run may not move them."""
    if ctx.session.on("lease_fencing"):
        journal.check_lease(ctx.conn, ctx.run)


def _note(ctx: Context, tool: Tool, attempt: int, words: str, status: str, wait: float = 0) -> None:
    events.emit(
        ctx.conn,
        ctx.session.id,
        "attempt",
        f"{tool.name}: {words}",
        run_id=ctx.run.id,
        step=ctx.step,
        status=status,
        payload={"op_id": ctx.op_id, "attempt": attempt, "wait": wait},
    )
