"""Counting tokens by one local rule: a token is four bytes of UTF-8, rounded up.

This is an estimate. It decides whether a call may start. With a live model the provider's own numbers
decide what it cost.
"""

BYTES_PER_TOKEN = 4


def count(text: str) -> int:
    return -(-len(text.encode()) // BYTES_PER_TOKEN)
