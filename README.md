# Glassbox

A long-running agent you can take apart while it works.

It runs on your machine against mock services. On the left is the agent and its world: the chat, its disk, its bank, its mail. On the right is everything it did, step by step. Open a step and you see the exact bytes the model was given, where each block came from, what was left out, what the code decided, and what was on disk before and after.

You can kill it, freeze it, lose a reply, let its lease run out, shrink its context, lie to it in an invoice, and put it to sleep for two days. Then look at how it came back.

Status: being built. The design is in [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).
