"""Models. Bytes in, reply out; nothing else crosses this line."""

import json
import os
from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class Reply:
    raw: str  # the exact answer
    text: str
    calls: list[dict[str, Any]]  # [{name, args}]; args is None when the model wrote broken JSON
    tokens_input: int | None = None  # None: the model does not say, use our estimate
    tokens_cached: int | None = None
    tokens_output: int | None = None
    # Only the simulated model can say which rule fired, because it is made of rules.
    rules: list[dict[str, Any]] = field(default_factory=list)
    alternatives: list[dict[str, str]] = field(default_factory=list)


def mode(model: str) -> str:
    return "sim" if model == "sim" else "live"


def complete(model: str, request: str) -> Reply:
    if mode(model) == "sim":
        from lab.model import sim

        return parse(sim.complete(request))
    from lab.model import openai_compatible

    return parse(openai_compatible.complete(request))


def live_model() -> str | None:
    """The name of the live model, if the owner set one up."""
    if os.environ.get("GLASSBOX_BASE_URL") and os.environ.get("GLASSBOX_MODEL"):
        return os.environ["GLASSBOX_MODEL"]
    return None


def spend_cap() -> float:
    """What a session with a live model may cost at most, whatever a lesson says."""
    return float(os.environ.get("GLASSBOX_SPEND_CAP", "1.00"))


def parse(raw: str) -> Reply:
    data = json.loads(raw)
    message = data["choices"][0]["message"]
    calls = []
    for call in message.get("tool_calls") or []:
        try:
            args = json.loads(call["function"]["arguments"])
        except (ValueError, TypeError):
            args = None
        calls.append({"name": call["function"]["name"], "args": args})
    usage = data.get("usage") or {}
    return Reply(
        raw=raw,
        text=message.get("content") or "",
        calls=calls,
        tokens_input=usage.get("prompt_tokens"),
        tokens_cached=(usage.get("prompt_tokens_details") or {}).get("cached_tokens"),
        tokens_output=usage.get("completion_tokens"),
        rules=data.get("glassbox_rules", []),
        alternatives=data.get("glassbox_alternatives", []),
    )
