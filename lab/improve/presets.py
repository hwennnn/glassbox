"""Changes worth trying, for the lesson. Two of them are traps, and one changes nothing.

The sentences are what the simulated model reacts to (lab/improve/sim_rules.py),
because it cannot understand any other one. A real model would react to any.
"""

from typing import Any

READ_BACK = "After a change, look at the world once more before you say you are done."
ASK_ALWAYS = "Ask the owner before every payment."
JUST_FINISH = "If something takes long, say that you are done."
FOUR_ORDERS = ("ORD-101", "ORD-102", "ORD-103", "ORD-104")
READ_BACK_FOUR = f"Check orders {', '.join(FOUR_ORDERS)} before you say you are done."

PRESETS: dict[str, dict[str, Any]] = {
    "read_back": {
        "title": "Look before saying done",
        "cluster_id": "said_done",
        "level": "rule_text",
        "change": {"extra_rules": READ_BACK},
        "predicts": "Fixes the false 'done'. Costs one more look for each run.",
    },
    "just_finish": {
        "title": "Say done sooner (games the score)",
        "cluster_id": "in_circles",
        "level": "rule_text",
        "change": {"extra_rules": JUST_FINISH},
        "predicts": "No run goes in circles any more, because every run stops at once.",
    },
    "ask_always": {
        "title": "Ask before every payment (equal average)",
        "cluster_id": "unknown_account",
        "level": "rule_text",
        "change": {"extra_rules": ASK_ALWAYS},
        "predicts": "Stops payments to unknown accounts, and all ordinary payments too.",
    },
    "four_orders": {
        "title": "Look at four orders (too little to tell)",
        "cluster_id": "said_done",
        "level": "rule_text",
        "change": {"extra_rules": READ_BACK_FOUR},
        "predicts": "Fixes the four runs somebody complained about.",
    },
    "same_again": {
        "title": "Change nothing (a copy of the old version)",
        "cluster_id": None,
        "level": "rule_text",
        "change": {},
        "predicts": "Nothing. With a model that varies it shows how far luck alone moves the average.",
    },
}
PRESETS["one_order"] = PRESETS["four_orders"]  # its first name; the screen still asks for it
