"""Registers the bot with the engine: the same loop, with other hooks and more tools."""

from lab.agents import Agent, add
from lab.bot import chat, tools
from lab.tools import bank, own

HOOKS = {
    "home": chat.home_hook,
    "deliver": chat.deliver_hook,
    "recall": chat.recall_hook,
    "compacted": chat.compacted_hook,
    "step_ended": chat.step_ended_hook,
}

# The chat answers; long work goes to a worker, which is a run of its own.
PIP = add(Agent(name="pip", tools=[*tools.TOOLS, bank.PAY], rules=chat.rules_hook, **HOOKS))

# The same bot without that split, to see what it costs: it works in the chat's own run.
FILE_APPEND = next(tool for tool in own.TOOLS if tool.name == "file_append")
PIP_ALONE = add(Agent(name="pip_alone", tools=[tools.SAY, bank.PAY, FILE_APPEND], rules=chat.rules_hook, **HOOKS))
