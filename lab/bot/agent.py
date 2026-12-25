"""Registers the bot with the engine: the same loop, with other hooks and more tools."""

from dataclasses import replace

from lab.agents import Agent, add
from lab.bot import chat, tools
from lab.memory import tidy_run
from lab.tools import bank, own

# The chat answers; long work goes to a worker, which is a run of its own.
PIP = add(
    Agent(
        name="pip",
        tools=[*tools.TOOLS, bank.PAY],
        rules=chat.rules_hook,
        home=chat.home_hook,
        deliver=chat.deliver_hook,
        recall=chat.recall_hook,
        compacted=chat.compacted_hook,
        step_ended=chat.step_ended_hook,
    )
)

# The same bot without that split, to see what it costs: it works in the chat's own run.
FILE_APPEND = next(tool for tool in own.TOOLS if tool.name == "file_append")
PIP_ALONE = add(replace(PIP, name="pip_alone", tools=[tools.SAY, bank.PAY, FILE_APPEND]))

# The nightly tidy-up: no tools, one step, and what it writes is only a draft.
add(tidy_run.TIDY)
