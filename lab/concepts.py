"""The names of the mechanisms, one line each, and where to read the code. Steps link to these."""

import importlib
import importlib.util
from dataclasses import asdict, dataclass

from lab.paths import ROOT


@dataclass(frozen=True)
class Concept:
    id: str
    title: str
    one_line: str
    lesson: int
    code: str

    def as_json(self) -> dict[str, str]:
        full = asdict(self)
        return {k: full[k] for k in ("id", "title", "one_line", "code")} | {"doc": page(self.lesson)}


def page(lesson: int) -> str:
    """The page starts with the number of the lesson. The rest of the name is for people."""
    found = sorted((ROOT / "docs" / "lessons").glob(f"{lesson:02d}-*.md"))
    return str(found[0].relative_to(ROOT)) if found else f"docs/lessons/{lesson:02d}.md"


_ALL = [
    Concept("step", "One step", "One model call and what it asked for, in small phases.", 1, "lab/loop.py"),
    Concept("context", "Context", "What the model sees is chosen again for every call.", 1, "lab/context/assemble.py"),
    Concept("journal", "Journal", "Intent before a call, result after it.", 2, "lab/journal.py"),
    Concept("replayed", "Read back", "A saved result is used again. It is never done again.", 2, "lab/ops.py"),
    Concept("crash", "Crash", "SIGKILL on a real process, at a named line.", 2, "lab/faults.py"),
    Concept("unknown", "Unknown outcome", "No answer means neither done nor failed.", 3, "lab/ops.py"),
    Concept("reconcile", "Reconcile", "Find out what happened before trying again.", 3, "lab/tools/bank.py"),
    Concept("idempotency", "Idempotency key", "Same key, same payment, for 24 hours.", 3, "lab/services/bank.py"),
    Concept("lease", "Lease and heartbeat", "One owner at a time, for as long as it can beat.", 4, "lab/leases.py"),
    Concept("fencing", "Fencing", "A write with an old lease number is refused by the store.", 4, "lab/journal.py"),
    Concept("compaction", "Compaction", "Old steps become one lossy summary.", 5, "lab/context/compact.py"),
    Concept("pins", "Pinned facts", "Limits, amounts and ids are copied by code.", 5, "lab/context/pins.py"),
    Concept("spill", "Spill", "A long result goes to disk; its end and its path stay.", 5, "lab/ops.py"),
    Concept("cache", "Prompt cache", "Equal bytes from the start cost a tenth.", 6, "lab/context/cache.py"),
    Concept("park", "Parked", "Asleep is a row in a table, not a process.", 7, "lab/scheduler.py"),
    Concept("volume", "The disk", "A copy is older than the journal. The journal wins.", 7, "lab/volume.py"),
    Concept("approval", "Approval", "A yes is for exact arguments, once.", 8, "lab/policy/approvals.py"),
    Concept("permission", "Permission gate", "Code decides at the moment of the call.", 9, "lab/policy/permissions.py"),
    Concept("provenance", "Provenance", "Outside text may not authorise.", 9, "lab/policy/permissions.py"),
    Concept("evaluator", "Evaluator", "Done means the world says so.", 10, "lab/heal/evaluator.py"),
    Concept("retry", "Retry", "Only for what surely did not happen, with growing waits.", 10, "lab/heal/attempts.py"),
    Concept("stuck", "Stuck", "Alive and busy, and nothing new.", 11, "lab/heal/stuck.py"),
    Concept("breaker", "Circuit breaker", "Stop calling a service that keeps failing.", 11, "lab/heal/breaker.py"),
    Concept("budget", "Reserve, then settle", "Set the worst case aside before the call.", 12, "lab/policy/budget.py"),
    Concept("kill-switch", "Kill switch", "Stops runs, claims and wake-ups, from outside.", 12, "lab/settings.py"),
    Concept("program", "Program version", "A run keeps the program it began with.", 20, "lab/programs.py"),
    Concept("undo", "Undo", "Each done thing has an opposite, and each opposite runs once.", 21, "lab/undo.py"),
    Concept("poison", "Poison job", "Three tries with growing waits, then the shelf.", 22, "lab/shelf.py"),
    Concept("due_time", "Planned time", "Each planned time of an alarm has one run.", 23, "lab/alarm.py"),
    Concept("cancel", "Cancel", "Nothing new starts; what was under way is settled first.", 12, "lab/loop.py"),
]  # fmt: skip

# The bot's part keeps its own list, if that part is there.
_bot = importlib.import_module("lab.bot.concepts") if importlib.util.find_spec("lab.bot") else None
_ALL += [Concept(*row) for row in _bot.CONCEPTS] if _bot else []
CONCEPTS = {concept.id: concept for concept in _ALL}
OF_EVENT: dict[str, str] = _bot.OF_EVENT if _bot else {}
