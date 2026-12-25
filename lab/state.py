"""The state of a run is a fold over its journal, and nothing else.

`fold` reads entries in order and builds the state. It touches no clock, no model and no service, so
the same entries give the same state on any machine: that is what makes a restart and a replay work.
"""

from collections.abc import Iterable
from dataclasses import asdict, dataclass, field
from typing import Any

from lab.blobs import hash_of
from lab.context import pins
from lab.journal import Entry


@dataclass
class Turn:
    """One message of the conversation, as the model will see it."""

    step: int
    role: str  # user | assistant | tool
    title: str
    text: str
    event: int
    trust: str = "system"
    op_id: str | None = None
    calls: list[dict[str, Any]] = field(default_factory=list)  # for assistant: [{id, name, args}]
    left_out_chars: int = 0  # spilled to disk, not in `text`


@dataclass
class Summary:
    id: str
    up_to_step: int
    text: str
    event: int


@dataclass
class State:
    home: list[dict[str, Any]] = field(default_factory=list)
    turns: list[Turn] = field(default_factory=list)
    summaries: list[Summary] = field(default_factory=list)
    pinned: dict[str, dict[str, Any]] = field(default_factory=dict)
    plan: list[str] = field(default_factory=list)
    ops: dict[str, dict[str, Any]] = field(default_factory=dict)  # op_id -> tool, args, phase
    seen: list[str] = field(default_factory=list)  # hashes of results already had: a repeat is not progress
    idle_steps: int = 0
    nudges: int = 0
    repairs: int = 0
    cost: float = 0.0

    def summarised_up_to(self) -> int:
        return self.summaries[-1].up_to_step if self.summaries else 0

    def live_turns(self) -> list[Turn]:
        """Turns not covered by a summary. The covered ones stay in the journal and can be searched."""
        return [turn for turn in self.turns if turn.step > self.summarised_up_to()]

    def as_json(self) -> dict[str, Any]:
        return asdict(self)

    def hash(self) -> str:
        return hash_of(self.as_json())


def fold(entries: Iterable[Entry], state: State | None = None) -> State:
    state = state or State()
    for entry in entries:
        apply(state, entry)
    return state


def apply(state: State, entry: Entry) -> None:
    data = entry.payload
    match (entry.kind, entry.phase):
        case ("deliver", "result"):
            state.home = state.home or data["home"]
            for note in data["notes"]:
                state.turns.append(
                    Turn(entry.step, "user", note["title"], note["text"], entry.event_seq, note["trust"])
                )
                pins.from_note(state.pinned, note, entry.event_seq)
            if data["notes"]:
                state.idle_steps = 0
        case (_, "paid"):  # money that is gone, whatever became of the answer
            state.cost += data["cost"]
        case ("model", "result"):
            state.cost += data["cost"]
            state.turns.append(
                Turn(entry.step, "assistant", "Reply", data["text"], entry.event_seq, "model", calls=data["calls"])
            )
        case ("compact", "result"):
            state.cost += data.get("cost", 0)  # journals from before the phase "paid" have it here
            state.summaries.append(Summary(data["id"], data["up_to_step"], data["text"], entry.event_seq))
        case ("tool", phase):
            state.ops[entry.op_id] = {
                "tool": entry.tool,
                "args": data["args"],
                "phase": phase,
                "event": entry.event_seq,
            }
            if phase in ("result", "failed", "reconciled"):
                _tool_closed(state, entry, data)
        case ("note", _):
            state.idle_steps = data["idle_steps"]
            state.nudges = data["nudges"]
            state.repairs = data["repairs"]


# A step that only used these has not moved the work: they are the agent talking to itself.
NOT_PROGRESS = ("plan_set", "file_append", "wait", "ask_owner", "finish")


def _tool_closed(state: State, entry: Entry, data: dict[str, Any]) -> None:
    result = data["result"]
    turn = Turn(entry.step, "tool", entry.tool or "", result["text"], entry.event_seq, result["trust"], entry.op_id)
    turn.left_out_chars = max(0, len(data.get("full_text", "")) - len(result["text"]))
    state.turns.append(turn)
    mark = hash_of([entry.tool, data.get("full_text", result["text"])])
    if entry.tool not in NOT_PROGRESS and mark not in state.seen:
        state.seen.append(mark)
    if "plan" in result["data"]:
        state.plan = result["data"]["plan"]
    if result["ok"]:
        pins.from_result(state.pinned, entry.tool or "", data["args"], result["data"], entry.event_seq)
