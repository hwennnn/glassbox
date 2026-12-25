"""Calling a service over HTTP, and saying honestly what we know afterwards.

The same broken connection means two things. On a read it means "ask again". On an effect it means
nobody here knows whether it happened, and that is an answer of its own: `ambiguous`.
"""

import http.client
import json
import socket
import sqlite3
import time
from dataclasses import dataclass
from typing import Any

from lab import clock, faults, journal, settings
from lab.tools.base import Context, Result

TIMEOUT = 10.0  # real seconds; the services are on this machine
SECONDS = {"bank": 2.0}  # simulated seconds that one call takes; all others take one
WORLD_PATIENCE = 3.0  # real seconds in which a dead services process is started again


class WorldAway(Exception):
    """The services do not answer, so nobody can look at the world now."""


@dataclass(frozen=True)
class Reply:
    status: int  # 0: no answer came
    body: Any
    sent: bool = True  # False: the request never left, so nothing can have happened

    @property
    def ok(self) -> bool:
        return self.status == 200


class NotNow(Exception):
    """The request was not sent, because the run may not touch the world any more."""


def last_look(ctx: Context) -> None:
    """Asked right before each try of an effect, because everything we knew may be old by now.

    This worker may have been frozen between its intent and this line. Then the lease has moved on, somebody else
    has settled the matter, and sending now would do it a second time.

    A gap remains, and no check here can close it: a process can freeze after this look and before the bytes
    leave. Only the receiver can close it, by remembering our key or by refusing an old lease number. The fault
    point `after_last_look` stands in that gap, and lesson 4 freezes a worker there.
    """
    if ctx.session.on("lease_fencing"):
        journal.check_lease(ctx.conn, ctx.run)
    if settings.stopped(ctx.conn):
        raise NotNow("The kill switch is on")
    row = ctx.conn.execute("SELECT cancel_requested FROM run WHERE id = ?", (ctx.run.id,)).fetchone()
    if row["cancel_requested"] and not ctx.cancelling:
        raise NotNow("Cancel was asked")


def call(
    ctx: Context, service: str, action: str, body: dict[str, Any], *, key: str | None = None, effect: bool = False
) -> Reply:
    headers = {"X-Session": ctx.session.id, "X-Op-Id": ctx.op_id}
    if key:
        headers["Idempotency-Key"] = key

    def pass_by(point: str) -> None:
        faults.pass_point(
            ctx.conn, ctx.session.id, ctx.run.id, ctx.step, ctx.run.lease_owner or "", point,
            service=service, action=action,
        )  # fmt: skip

    if effect:
        last_look(ctx)
        pass_by("after_last_look")

    def answer_is_waiting() -> None:
        # The bytes of the answer are here, but we have not read them. For the service it is done.
        if effect:
            pass_by("service_committed_no_reply")

    reply = post(_address(ctx.conn), service, action, body, headers, answer_is_waiting)
    if reply.sent:
        if ctx.session.on("lease_fencing"):
            journal.check_lease(ctx.conn, ctx.run)  # a late worker may not move the clock that all share
        clock.advance(ctx.conn, SECONDS.get(service, 1.0))
    return reply


def world(conn: sqlite3.Connection, session_id: str, action: str, body: dict[str, Any] | None = None) -> Any:
    """For the lab itself (seeding, the evaluator, the trace), not for the agent.

    These calls can be made twice without harm, so a short absence is waited out here.
    """
    deadline = time.monotonic() + WORLD_PATIENCE
    while True:
        reply = post(_address(conn), "world", action, body or {}, {"X-Session": session_id})
        if reply.status:
            break
        if time.monotonic() > deadline:
            raise WorldAway(f"the services do not answer: {reply.body['error']}")
        time.sleep(0.05)
    if not reply.ok:
        raise RuntimeError(f"world/{action}: {reply.status} {reply.body}")
    return reply.body


def ask(conn: sqlite3.Connection, session_id: str, service: str, action: str, body: dict[str, Any]) -> Any:
    """A read by the scheduler, outside any run."""
    reply = post(_address(conn), service, action, body, {"X-Session": session_id})
    return reply.body if reply.ok else None


def post(
    address: tuple[str, int] | None,
    service: str,
    action: str,
    body: dict[str, Any],
    headers: dict[str, str],
    before_reading: Any = lambda: None,
) -> Reply:
    if address is None:
        return Reply(0, {"error": "the services are not running"}, sent=False)
    connection = http.client.HTTPConnection(*address, timeout=TIMEOUT)
    try:
        try:
            connection.connect()
        except OSError as error:
            return Reply(0, {"error": str(error)}, sent=False)
        try:
            connection.request("POST", f"/{service}/{action}", json.dumps(body), headers)
            connection.sock.recv(1, socket.MSG_PEEK)  # wait until an answer has arrived, without reading it
            before_reading()
            response = connection.getresponse()
            return Reply(response.status, json.loads(response.read()))
        except (OSError, http.client.HTTPException) as error:
            return Reply(0, {"error": f"no reply ({type(error).__name__})"})
    finally:
        connection.close()


def failed(reply: Reply, *, effect: bool) -> Result:
    """Sort a bad reply into the kinds of trouble that need different answers."""
    words = reply.body.get("error", "") if isinstance(reply.body, dict) else ""
    if not reply.sent:
        return Result(f"ERROR: the service cannot be reached. {words}", ok=False, error="transient")
    if reply.status == 429:
        after = reply.body.get("retry_after", 0)
        return Result(f"ERROR 429: {words}", {"retry_after": after}, ok=False, error="transient")
    if reply.status == 0 or reply.status >= 500:
        # A 500 after a commit looks the same as a 500 before it.
        kind = "ambiguous" if effect else "transient"
        return Result(f"ERROR {reply.status or 'no reply'}: {words}", ok=False, error=kind)
    # 422 is a clear no to the thing itself. The others say that the question was wrong, and that can be mended.
    data = {"refused": True} if reply.status == 422 else {}
    return Result(f"ERROR {reply.status}: {words}", data, ok=False, error="permanent")


def _address(conn: sqlite3.Connection) -> tuple[str, int] | None:
    url = settings.get(conn, "services_url")
    if url is None:
        return None  # not started yet, or just being started again
    host, port = url.removeprefix("http://").split(":")
    return host, int(port)
