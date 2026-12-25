"""Every fault the lab can cause, with the protections on and with one of them off.

`rows.py` says what is tried, `cell.py` runs one of them in a lab of its own, `judge.py` reads the world afterwards,
`job.py` runs many and keeps what came out. See docs/STRESS.md.
"""

# For every page that counts or lists all runs. These break things on purpose, eighty at a time, and would drown the
# others. A condition on any table with a session_id.
NOT_A_TEST = "session_id NOT IN (SELECT session_id FROM stress_run WHERE session_id IS NOT NULL)"
