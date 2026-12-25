"""Workers that take turns, one phase each, so that a printed lesson is the same on every computer.

Two workers are two processes, and the computer decides who gets on faster. On a busy one it decides otherwise, and
then the same lesson tells another story each time. In the app that is right: it is what really happens. A page that
quotes a lesson needs one story. So when a lesson is played for its text, a worker stops between two phases and waits
until the supervisor says go. The two are still two processes and still get in each other's way, always in the same
order.

The talk goes through a socket and not through the database, because a socket also ends when a process dies.
"""

import select
import socket
import subprocess
from collections.abc import Callable

READY, GO = b".", b"!"
_mine: socket.socket | None = None  # in a worker: its line to the supervisor. None: no turns, just run


# --- in the worker ---


def join(number: str) -> None:
    global _mine
    _mine = socket.socket(fileno=int(number))


def taken() -> bool:
    return _mine is not None


def wait() -> None:
    """My turn is over. Come back when the next one begins."""
    if _mine is not None:
        _mine.sendall(READY)
        _mine.recv(1)


# --- in the supervisor ---


class Line:
    """The line to one worker."""

    def __init__(self) -> None:
        self.ours, self.theirs = socket.socketpair()
        self.ready = False  # it stands at the door and waits for its turn

    def started(self) -> None:
        self.theirs.close()  # the worker has it now. While we hold a copy, we would never see it end

    def one_turn(self, process: subprocess.Popen[bytes], frozen: Callable[[], bool]) -> None:
        """Let it do one phase, and return when it has. Or when it froze, or died: then nobody waits for it."""
        if not self.ready and not self._arrives(process, frozen):
            return
        self.ready = False
        try:
            self.ours.sendall(GO)
        except OSError:  # it died at the door
            process.wait()
            return
        self._arrives(process, frozen)

    def _arrives(self, process: subprocess.Popen[bytes], frozen: Callable[[], bool]) -> bool:
        while not select.select([self.ours], [], [], 0.02)[0]:
            if frozen():
                return False
        try:
            self.ready = self.ours.recv(1) == READY
        except OSError:
            self.ready = False
        if not self.ready:
            process.wait()  # the line has ended, so the process has too, or will in a moment
        return self.ready
