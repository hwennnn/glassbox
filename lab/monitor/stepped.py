"""Which protections really did something, told from the events they leave behind.

The Monitor page counts steps with these conditions and Explore filters with the same ones, so a number and the list
behind it cannot disagree.
"""

import sqlite3
from typing import Any

# guard: (what it did, the condition on an event)
STEPPED_IN: dict[str, tuple[str, str]] = {
    "permission_gate": (
        "A rule stopped a call or asked you",
        "type = 'phase.gate' AND summary NOT LIKE '%: not now,%' AND (status = 'fail' OR summary LIKE '%: ask,%')",
    ),
    "journal": (
        "Read back, not done again",
        "type = 'phase.result' AND status = 'skipped' AND summary LIKE 'Already in the journal%'",
    ),
    "evaluator": (
        "Looked at the world and said no",
        "type = 'phase.check' AND status = 'fail' AND summary NOT LIKE 'stuck%' AND summary NOT LIKE 'Step limit%'",
    ),
    "stuck_detection": (
        "Noticed that nothing moves",
        "type = 'phase.check' AND status = 'fail' AND summary LIKE 'stuck%'",
    ),
    "budget_reserve": ("Refused to spend", "type = 'budget.refused'"),
    "circuit_breaker": ("Stopped calls to a failing service", "type = 'breaker' AND summary LIKE '%: open,%'"),
    "lease_fencing": ("Refused a late worker", "type = 'lease.refused'"),
}  # fmt: skip


def steps_where(guard: str) -> str:
    """A condition on the table span. A late worker is refused outside any step: it counts for the last one it had."""
    if guard not in STEPPED_IN:
        raise ValueError(f"no protection called {guard}")
    step = (
        "coalesce(event.step, (SELECT step FROM event AS e WHERE e.run_id = event.run_id AND e.worker = event.worker"
        " AND e.step IS NOT NULL ORDER BY e.seq DESC LIMIT 1))"
    )
    return f"(run_id, step, worker) IN (SELECT run_id, {step}, worker FROM event WHERE {STEPPED_IN[guard][1]})"


def count(conn: sqlite3.Connection, where: str, values: list[Any]) -> list[dict[str, Any]]:
    found = []
    for guard, (words, _) in STEPPED_IN.items():
        n = conn.execute(f"SELECT count(*) AS n FROM span{where} AND {steps_where(guard)}", values).fetchone()["n"]
        if n:
            found.append({"guard": guard, "words": words, "n": n})
    return sorted(found, key=lambda row: -row["n"])
