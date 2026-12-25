"""The process that runs one question in SQL: `python -m lab.traces.ask`. lab/traces/sql.py starts it, and kills it.

The question comes in as text and the answer goes out as JSON. A first empty line says: I am ready, the clock may start.
"""

import json
import sys

from lab.orphan import exit_with_parent
from lab.traces import sql


def main() -> None:
    exit_with_parent()
    reader, refused = sql.open_guarded()
    print(flush=True)
    try:
        answer = sql.answer(reader, refused, sys.stdin.buffer.read().decode())
    except sql.Refused as error:
        answer = {"refused": str(error)}
    json.dump(answer, sys.stdout)


if __name__ == "__main__":
    main()
