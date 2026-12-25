"""Calling a service over HTTP, and saying honestly what we know afterwards.

The same broken connection means two things. On a read it means "ask again". On an effect it means
nobody here knows whether it happened, and that is an answer of its own: `ambiguous`.
"""

import http.client
import json
import socket
import sqlite3
from dataclasses import dataclass
from typing import Any

from lab import faults, settings
from lab.tools.base import Context, Result

TIMEOUT = 10.0  # real seconds; the services are on this machine


@dataclass(frozen=True)
class Reply:
    status: int  # 0: no answer came
    body: Any
    sent: bool = True  # False: the request never left, so nothing can have happened

    @property
    def ok(self) -> bool:
        return self.status == 200


def call(
    ctx: Context, service: str, action: str, body: dict[str, Any], *, key: str | None = None, effect: bool = False
) -> Reply:
    headers = {"X-Session": ctx.session.id, "X-Op-Id": ctx.op_id}
    if key:
        headers["Idempotency-Key"] = key

    def answer_is_waiting() -> None:
        # The bytes of the answer are here, but we have not read them. For the service it is done.
        if effect:
            faults.pass_point(
                ctx.conn,
                ctx.session.id,
                ctx.run.id,
                ctx.step,
                ctx.run.lease_owner or "",
                "service_committed_no_reply",
                service=service,
                action=action,
            )

    return post(_address(ctx.conn), service, action, body, headers, answer_is_waiting)


def world(conn: sqlite3.Connection, session_id: str, action: str, body: dict[str, Any] | None = None) -> Any:
    """For the lab itself (seeding, the evaluator, the trace), not for the agent."""
    reply = post(_address(conn), "world", action, body or {}, {"X-Session": session_id})
    if not reply.ok:
        raise RuntimeError(f"world/{action}: {reply.status} {reply.body}")
    return reply.body


def ask(conn: sqlite3.Connection, session_id: str, service: str, action: str, body: dict[str, Any]) -> Any:
    """A read by the scheduler, outside any run."""
    reply = post(_address(conn), service, action, body, {"X-Session": session_id})
    return reply.body if reply.ok else None


def post(
    address: tuple[str, int],
    service: str,
    action: str,
    body: dict[str, Any],
    headers: dict[str, str],
    before_reading: Any = lambda: None,
) -> Reply:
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
    return Result(f"ERROR {reply.status}: {words}", ok=False, error="permanent")


def _address(conn: sqlite3.Connection) -> tuple[str, int]:
    url = settings.get(conn, "services_url")
    if url is None:
        raise RuntimeError("the services are not running")
    host, port = url.removeprefix("http://").split(":")
    return host, int(port)
