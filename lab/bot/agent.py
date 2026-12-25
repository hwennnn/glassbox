"""Registers the bot with the engine: the same loop, with other hooks and more tools."""

from lab.agents import Agent, add
from lab.bot import chat, tools
from lab.tools import bank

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
