"""Traces: what the engine wrote down, told as spans. Everything here reads; nothing here steers a run.

titles.py    the words
spans.py     events of one run -> a tree of spans
table.py     the same spans as one wide table over all runs
explore.py   search, filters, counts and a histogram over that table
sql.py       questions in SQL, read only
blocks.py    what each context block cost over a run
"""
