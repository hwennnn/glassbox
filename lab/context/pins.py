"""Facts that must survive every summary: limits, amounts, account numbers, approvals.

Code copies them, word for word, out of the owner's messages and out of tool results. No model is
asked. A summary may say "keep an eye on spending"; the pin still says "never more than £300.00".
"""

import re
from typing import Any

Pins = dict[str, dict[str, Any]]

# A sentence of the owner that sounds like a rule is kept whole. Better one too many than one too few.
RULE = re.compile(r"\b(never|do not|don't|at most|no more than|only|must|limit)\b", re.IGNORECASE)


def money(pence: int) -> str:
    return f"£{pence / 100:,.2f}"


def from_note(pinned: Pins, note: dict[str, Any], event: int) -> None:
    if note["trust"] == "owner":
        for sentence in re.split(r"(?<=[.!?])\s+", note["text"].removeprefix("OWNER: ")):
            if RULE.search(sentence):
                _pin(pinned, f"rule {rule_name(sentence)}", f'OWNER RULE: "{sentence.strip()}"', event, "owner")
    for key, text in note.get("pins", {}).items():
        _pin(pinned, key, text, event, note["trust"])


def from_result(pinned: Pins, tool: str, args: dict[str, Any], data: dict[str, Any], event: int) -> None:
    for key, text in data.get("pins", {}).items():
        _pin(pinned, key, text, event, data.get("pin_trust", "tool"))


def rule_name(sentence: str) -> str:
    """A short, stable name for a rule, from its first words."""
    return "-".join(re.findall(r"[a-z0-9]+", sentence.lower())[:6])


def _pin(pinned: Pins, key: str, text: str, event: int, trust: str) -> None:
    # A newer value for the same key replaces the old one, and moves nothing else.
    pinned[key] = {"text": text, "event": event, "trust": trust}
