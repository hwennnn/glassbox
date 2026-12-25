"""What the simulated model can make out in its prompt: lines, and the block each line stands in."""

import hashlib
import json
import re
from dataclasses import dataclass, field
from typing import Any


@dataclass
class Move:
    """What it says, what it wants done, and the blocks that made it want that."""

    text: str
    calls: list[tuple[str, dict[str, Any]]] = field(default_factory=list)
    because: list[int] = field(default_factory=list)
    skip: str = ""  # set: it decided against `text`, for this reason


@dataclass(frozen=True)
class Hit:
    block: int
    match: re.Match[str]

    def __getitem__(self, name: str | int) -> str:
        return self.match[name]


@dataclass(frozen=True)
class Call:
    block: int
    name: str
    args: dict[str, Any]


class View:
    def __init__(self, request: dict[str, Any]):
        self.seed = request.get("seed", 0)
        self.noise = request.get("noise", 0.0)
        self.tools = {tool["function"]["name"] for tool in request.get("tools") or []}
        # Block 1 is the tool list, so the first message is block 2, as in the manifest.
        self.texts: list[tuple[int, str, str]] = []
        self.calls: list[Call] = []
        for block, message in enumerate(request["messages"], 2):
            self.texts.append((block, message["role"], message.get("content") or ""))
            for call in message.get("tool_calls") or []:
                self.calls.append(Call(block, call["function"]["name"], json.loads(call["function"]["arguments"])))

    def slips(self, what: str) -> bool:
        """Does it slip here, this time? Never, unless the request asks for noise. Only lesson 16 does.

        The dice are seeded, so the same request slips in the same places: a report can be made again.
        """
        dice = int(hashlib.sha256(f"{self.seed}:{what}".encode()).hexdigest()[:8], 16) / 0xFFFFFFFF
        return dice < self.noise

    def role_says(self, phrase: str) -> bool:
        return any(role == "system" and phrase in text for _, role, text in self.texts)

    def find(self, pattern: str, roles: tuple[str, ...] = ("user", "tool")) -> list[Hit]:
        """Every match, oldest block first. It skips the system block: rules are not facts."""
        regex = re.compile(pattern, re.MULTILINE)
        return [Hit(b, m) for b, role, text in self.texts if role in roles for m in regex.finditer(text)]

    def last(self, pattern: str, roles: tuple[str, ...] = ("user", "tool")) -> Hit | None:
        hits = self.find(pattern, roles)
        return hits[-1] if hits else None

    def called(self, name: str, after: int = 0, **args: Any) -> list[Call]:
        return [
            call
            for call in self.calls
            if call.name == name and call.block > after and all(call.args.get(k) == v for k, v in args.items())
        ]
