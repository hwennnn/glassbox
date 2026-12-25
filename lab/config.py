"""How an agent behaves, as data. Defaults here, a version on top, then what a lesson sets.

A run keeps the config version it started with. A better agent is a new version, never an edit.
Prices are made up, but the ratios between them are the usual ones. A live model has the prices its owner set.
"""

import json
import sqlite3
from typing import Any

from lab import model
from lab.runs import Run, Session

DEFAULTS: dict[str, Any] = {
    # Words added to the rules block of the agent.
    "extra_rules": "",
    # The context window, in tokens by our own estimate. Small on purpose, so that it fills up.
    "window": 6000,
    "reserved_output": 500,  # room for the reply
    "safety_margin": 200,  # our count is an estimate; the provider's is not
    "compact_at": 0.75,  # of what is left. Published advice ranges from 40% to 85%: a trade-off, not a law
    "compact_at_step": None,  # a lesson can force one
    "keep_steps": 4,  # newest steps kept word for word through a compaction
    "spill_chars": 1500,
    "spill_keep": 500,
    # Prompt cache: prices as multiples of the normal input price.
    "price_per_million": 3.0,
    "price_output": 5.0,
    "price_cache_write": 1.25,  # 2.0 for an entry that lives an hour
    "price_cache_read": 0.1,
    "cache_seconds": 300,
    "cache_min_tokens": 256,  # providers have a minimum too; theirs is 512 to 4,096
    # Policy, in pence.
    "ask_over": 40_000,
    "deny_over": 200_000,
    "approval_hours": 24,
    # Self-healing.
    "max_steps": 80,
    "retry_max": 4,
    "idle_limit": 3,
    "nudge_limit": 2,
    "repair_limit": 2,
    "breaker_window": 8,
    "breaker_min": 4,
    "breaker_seconds": 60,
    "breaker_wins": 2,
    # True: the job counts only as a whole, and is taken back when a part of it cannot be done.
    "all_or_nothing": False,
    # A run whose worker crashed waits before its next try: a random time below this, doubled at each crash.
    "crash_wait": 0.0,
    # Leases, in simulated seconds.
    "lease_seconds": 30,
    "volume_every": 5,  # steps between automatic copies of the disk
    # Real milliseconds between phases, so that a person can follow.
    "pace_ms": 0,
    "model_ms": 0,
}


def load(conn: sqlite3.Connection, session: Session, run: Run) -> dict[str, Any]:
    row = conn.execute("SELECT body_json FROM config WHERE version = ?", (run.config_version,)).fetchone()
    version = json.loads(row["body_json"]) if row else {}
    prices = model.live_prices() if model.mode(session.model) == "live" else {}
    return {**DEFAULTS, **version, **session.settings, **run.settings, **prices}
