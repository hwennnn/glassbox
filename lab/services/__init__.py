"""The mock world: a bank, a mail server, texts, orders, an inbox and documents.

It runs as its own process with its own database, because what the world has done must not depend on
the worker that asked for it. Each service gives a different way out of "did it happen?".
"""
