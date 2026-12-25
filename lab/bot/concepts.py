"""The mechanisms of lessons 13 to 19, for the links beside a step. Same fields as in lab/concepts.py."""

# id, title, one line, lesson, where to read the code
CONCEPTS = [
    ("receipt", "Receipts", "A hash of what the model was told, to compare with the disk.", 13, "lab/bot/receipts.py"),
    ("silence", "NO_REPLY", "Looked, and said nothing. That is an answer too.", 13, "lab/bot/sends.py"),
    ("send", "Written before sent", "A reply ends as accepted, rejected or unknown.", 13, "lab/bot/sends.py"),
    ("router", "Chat apart from work", "Long work gets a run of its own; the chat stays free.", 14, "lab/bot/tools.py"),
    ("mailbox", "Mailbox", "Handed again until it is acknowledged. One reader.", 14, "lab/bot/mailbox.py"),
    ("item", "Items", "The list of work, with versions, outside the context.", 14, "lab/bot/items.py"),
    ("dispatch", "Task and dispatch", "The work, and one try at it.", 14, "lab/bot/workers.py"),
    ("trigger", "Wake-ups", "A row with a time, not a timer in memory.", 14, "lab/bot/triggers.py"),
    ("memory", "Recall", "Which facts go in, and why the others do not.", 15, "lab/memory/recall.py"),
    ("trust", "Who said it", "Trust belongs to the source of a fact.", 15, "lab/memory/provenance.py"),
    ("putback", "Put back", "A line leaves memory only when somebody says forget.", 15, "lab/memory/notes.py"),
    ("tidy", "Tidy-up", "The model drafts, code checks, code writes.", 15, "lab/memory/consolidate.py"),
    ("cluster", "Failures, counted", "The first wrong step of each run, by kind.", 16, "lab/improve/cluster.py"),
    ("gate", "Release gate", "Case by case, on cases the change never saw.", 16, "lab/improve/gate.py"),
    ("canary", "Canary", "A part of the new runs first, and a way back.", 16, "lab/improve/rollout.py"),
    ("skill", "Skill", "Know-how in a text of its own, read only when it is needed.", 17, "lab/skills/agent.py"),
    ("skill-line", "The line of a skill", "Says when to use it. Tested with requests.", 17, "lab/skills/trial.py"),
    ("helper", "Helper", "A run of its own, with a clean context and a small purse.", 18, "lab/hands/team.py"),
    ("digest", "Digest", "A short answer. Code checks that its words were really read.", 18, "lab/hands/check.py"),
    ("contract", "Contract", "What done means, written before the work begins.", 19, "lab/shift/agent.py"),
    ("recovery-note", "Recovery note", "Done, blocked, and the exact next step.", 19, "lab/shift/foreman.py"),
    ("checker", "Checker", "Looks for itself, and is not told what the worker thinks.", 19, "lab/shift/agent.py"),
]  # fmt: skip

# An event in a step -> the concept it shows.
OF_EVENT = {
    "bot.update_told": "receipt", "receipts.cleared": "receipt", "reply.silent": "silence", "reply.accepted": "send",
    "reply.unknown": "send", "mail.handed": "mailbox", "mail.replayed": "mailbox", "mail.held": "router",
    "dispatch.started": "dispatch", "item.asked": "item", "item.status": "item", "trigger.set": "trigger",
    "memory.write": "trust", "memory.put_back": "putback", "tidy.drafted": "tidy",
    "skill.read": "skill", "skill.judged": "gate",
    "helpers.ended": "digest", "heads.counted": "helper",
    "job.planned": "contract", "job.note": "recovery-note", "job.checked": "checker",
}  # fmt: skip
