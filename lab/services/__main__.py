"""The services process: `python -m lab.services --port 4701`.

It opens lab.db for two things only: to read the one clock, and to ask whether a fault was armed here.
"""

import argparse
import json
import sqlite3
import threading
import time
from collections.abc import Callable
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

from lab import clock, db, events, faults
from lab.orphan import exit_with_parent
from lab.services import bank, post, records, store


class Call:
    def __init__(self, world: sqlite3.Connection, lab: sqlite3.Connection, headers: Any, body: dict[str, Any]):
        self.world, self.lab, self.body = world, lab, body
        self.session: str = headers.get("X-Session", "")
        self.key: str | None = headers.get("Idempotency-Key")
        self.op_id: str | None = headers.get("X-Op-Id")  # only for our trace; no service acts on it
        self.now = clock.now(lab, self.session)


# (service, action) -> what it does. The path is /<service>/<action>.
ACTIONS: dict[tuple[str, str], Callable[[Call], Any]] = {
    ("bank", "pay"): lambda c: bank.pay(c.world, c.session, c.now, c.body, c.key, c.op_id),
    ("bank", "refund"): lambda c: bank.refund(c.world, c.session, c.now, c.body, c.key, c.op_id),
    ("bank", "lookup"): lambda c: bank.lookup(c.world, c.session, c.body["reference"]),
    ("mail", "send"): lambda c: post.send_mail(c.world, c.session, c.now, c.body, c.op_id),
    ("mail", "search"): lambda c: post.search_outbox(c.world, c.session, c.body["reference"]),
    ("texts", "send"): lambda c: post.send_text(c.world, c.session, c.now, c.body, c.op_id),
    ("orders", "get"): lambda c: records.get_order(c.world, c.session, c.body["order_id"]),
    ("orders", "set"): lambda c: records.set_order(c.world, c.session, c.now, c.body, c.op_id),
    ("vans", "book"): lambda c: records.book_van(c.world, c.session, c.now, c.body, c.op_id),
    ("vans", "free"): lambda c: records.book_van(c.world, c.session, c.now, c.body, c.op_id, "free"),
    ("inbox", "list"): lambda c: records.list_inbox(c.world, c.session, c.now),
    ("inbox", "read"): lambda c: records.read_mail(c.world, c.session, c.now, c.body["mail_id"]),
    ("inbox", "next"): lambda c: records.next_arrival(c.world, c.session, c.now, c.body["sender"]),
    ("documents", "read"): lambda c: records.read_document(c.world, c.session, c.body["document_id"]),
    ("documents", "search"): lambda c: records.search_documents(c.world, c.session, c.body["query"]),
    ("suppliers", "list"): lambda c: records.suppliers(c.world, c.session),
    # For the lab, not for the agent. No faults here.
    ("world", "all"): lambda c: store.everything(c.world, c.session),
    ("world", "seed"): lambda c: store.seed(c.world, c.session, c.body, c.now),
    ("world", "snapshot"): lambda c: store.snapshot(c.world, c.session, c.body["label"]),
    ("world", "restore"): lambda c: store.restore(c.world, c.body["from"], c.body["label"], c.session),
}


class NoReply(Exception):
    """Close the connection without a word."""


def answer(call: Call, service: str, action: str) -> tuple[int, Any]:
    """Run one call, with whatever fault was armed for it. Returns a status and a body."""
    fault, extra = _fault(call, service, action)
    if fault == "error_500":
        return 500, {"error": "internal error"}
    if fault == "rate_limited":
        return 429, {"error": "too many requests", "retry_after": 20}
    if fault == "says_ok_does_nothing":
        return 200, {"status": "200 OK"}  # the lie: nothing was done
    try:
        result = ACTIONS[service, action](call)
    except KeyError as error:
        return 404, {"error": str(error.args[0])}
    except records.Stale as error:
        return 409, {"error": str(error)}
    except (bank.Refused, records.Full) as error:
        return 422, {"error": str(error)}
    if fault == "lost_reply":
        raise NoReply  # the work above is already committed
    if fault == "empty_page" and "body" in result:
        result = {**result, "body": None}
    if fault == "slow":
        clock.advance(call.lab, extra.get("seconds", 360))
    return 200, result


def _fault(call: Call, service: str, action: str) -> tuple[str | None, dict[str, Any]]:
    if service == "world":
        return None, {}
    for point in faults.SERVICE_FAULTS:
        # Also which document or order was asked for, so that one of many can be the bad one.
        named = {name: value for name, value in call.body.items() if name.endswith("_id")}
        facts = {**named, "service": service, "action": action, "run": (call.op_id or "").split(":")[0]}
        match = faults.take(call.lab, call.session, point, facts)
        if match is not None:
            words = f"{service} {action}: {faults.SERVICE_FAULTS[point]}"
            run, step = (call.op_id or "").split(":")[:2] if call.op_id else (None, None)
            events.emit(
                call.lab,
                call.session,
                f"fault.{point}",
                words,
                run_id=run,
                step=int(step) if step else None,
                actor="fault",
                status="fail",
            )
            return point, match
    return None, {}


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def do_GET(self) -> None:
        self._send(200, {"ok": True})  # is the process up?

    def do_POST(self) -> None:
        # Our workers call this address by number and never from a page. A browser always gives itself away here.
        port = self.connection.getsockname()[1]
        if self.headers.get("Host") != f"127.0.0.1:{port}" or self.headers.get("Origin"):
            self._send(403, {"error": "the services answer the lab only"})
            return
        body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
        _, service, action = self.path.split("/")
        world, lab = store.reopen(), db.reopen()
        try:
            if (service, action) not in ACTIONS:
                self._send(404, {"error": f"no such call {self.path}"})
                return
            self._send(*answer(Call(world, lab, self.headers, body), service, action))
        except NoReply:
            self.close_connection = True
        finally:
            world.close()
            lab.close()

    def _send(self, status: int, body: Any) -> None:
        raw = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Connection", "close")
        self.end_headers()
        self.wfile.write(raw)
        self.close_connection = True

    def log_message(self, format: str, *args: Any) -> None:
        pass


class Server(ThreadingHTTPServer):
    daemon_threads = True

    def handle_error(self, request: Any, client_address: Any) -> None:
        pass  # a killed worker leaves a broken pipe behind; that is expected here


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=0)
    port = parser.parse_args().port
    store.connect().close()
    lab = db.connect()
    server = Server(("127.0.0.1", port), Handler)
    lab.execute(
        "INSERT OR REPLACE INTO setting(key, value) VALUES ('services_url', ?)",
        (f"http://127.0.0.1:{server.server_address[1]}",),
    )
    lab.close()
    exit_with_parent()
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        while True:
            time.sleep(3600)
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
