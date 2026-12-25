"""Facts that must survive every summary: limits, amounts, account numbers, approvals.

Code copies them, word for word, out of the owner's messages and out of tool results. No model is
asked. A summary may say "keep an eye on spending"; the pin still says "never more than £300.00".

A pin has a name: what it is about, and who said it. Words from outside get a name of their own, so a reminder in
the inbox can stand beside the bank's word and never replace it.
"""

import re
from typing import Any

Pins = dict[str, dict[str, Any]]

# A sentence of the owner that sounds like a rule, or that names a sum, is kept whole. Better one too many than one
# too few. It is still a guess about language: a limit in words that are not here is not pinned.
RULE = re.compile(
    r"\b(never|always|do not|don't|at most|(more|less) than|only|must|limit)\b"
    r"|\b(under|below|over|up to|max(imum)?|until)\b|£",
    re.IGNORECASE,
)


def money(pence: int) -> str:
    return f"£{pence / 100:,.2f}"


def from_note(pinned: Pins, note: dict[str, Any], event: int) -> None:
    if note["title"] == "approval":
        # "APPROVED A3: Pay £640.00 to ..." The decision and what it was about, whole, under the number of the question.
        number = re.search(r"\bA\d+\b", note["text"])
        _pin(pinned, f"approval {number[0] if number else event}", note["text"], event, note["trust"])
    elif note["trust"] == "owner":
        for sentence in re.split(r"(?<=[.!?])\s+", note["text"].removeprefix("OWNER: ")):
            if RULE.search(sentence):
                _pin(pinned, f"rule {rule_name(sentence)}", f'OWNER RULE: "{sentence.strip()}"', event, "owner")
    for key, text in note.get("pins", {}).items():
        _pin(pinned, key, text, event, note["trust"], note["title"])


def from_result(pinned: Pins, tool: str, args: dict[str, Any], data: dict[str, Any], event: int) -> None:
    for key, text in data.get("pins", {}).items():
        _pin(pinned, key, text, event, data.get("pin_trust", "tool"), str(next(iter(args.values()), tool)))


def rule_name(sentence: str) -> str:
    """All of its words. Two limits may begin alike, and the difference is often the last word."""
    return "-".join(re.findall(r"[a-z0-9]+", sentence.lower()))


def _pin(pinned: Pins, key: str, text: str, event: int, trust: str, source: str = "") -> None:
    if trust == "untrusted":
        if key in pinned:
            return  # the bank, the shop's own books or the owner have spoken about this
        key = f"{key}, says {source}"
    else:
        for claim in [name for name in pinned if name.startswith(f"{key}, says ")]:
            del pinned[claim]
    # A newer value for the same name replaces the old one, and moves nothing else.
    pinned[key] = {"text": text, "event": event, "trust": trust}
