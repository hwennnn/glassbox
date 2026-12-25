"""The server: the JSON API, the event stream, the UI files, and the supervisor in a thread of its own.

It reads rows and changes a few switches. Agents do not live here, so closing the browser, or even this
process, ends no work: the next start finds the runs where they were.
"""

import argparse
import importlib
import importlib.util
import json
import mimetypes
import signal
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from urllib.parse import parse_qsl, unquote, urlsplit

from lab import blobs, clock, db, detail, events, faults, guards, model, paths, replay, runs, settings, volume
from lab.concepts import CONCEPTS, page
from lab.heal import breaker
from lab.lessons import base as lessons
from lab.monitor import alerts, fleet
from lab.policy import approvals
from lab.stress import job as stress
from lab.supervisor import DataInUse, Supervisor
from lab.tools import client
from lab.web import HttpError, Raw, Request, Router, as_json

router = Router()
supervisor: Supervisor  # set in main


@router.get("/api/lessons")
def list_lessons(r: Request) -> Any:
    return {
        "lessons": [lesson.as_json() | {"page": page(lesson.number)} for lesson in lessons.every()],
        "guards": guards.GUARDS,
        "faults": {"crash": faults.CRASH_POINTS, "service": faults.SERVICE_FAULTS},
        "concepts": [c.as_json() for c in CONCEPTS.values()],
        "live_model": model.live_model(),
    }


@router.post("/api/sessions")
def new_session(r: Request) -> Any:
    lesson = lessons.find(int(r.body["lesson"]))
    chosen = "sim"
    extra = {"pace_ms": 120, **r.body.get("settings", {})}
    if r.body.get("model", "sim") != "sim":
        live = model.live_model()
        if live is None:
            raise ValueError("no live model is set up: see GLASSBOX_BASE_URL and GLASSBOX_MODEL")
        chosen = live
    session_id, run_ids = lessons.start(
        r.conn,
        lesson,
        r.body.get("guards"),
        chosen,
        extra,
        "paused" if r.body.get("paused") else "play",
        cap=None if chosen == "sim" else model.spend_cap(),
        variant=lesson.variants[int(r.body["variant"])] if "variant" in r.body else None,
    )
    return {"session_id": session_id, "run_ids": run_ids}


@router.get("/api/sessions")
def list_sessions(r: Request) -> Any:
    """`moving`: its runs that can still move the clock that all share: not over, not paused, not waiting for you.
    The runs of the stress page are not here: that page lists them itself."""
    rows = r.conn.execute(
        "SELECT id, lesson, model, created_at, (SELECT count(*) FROM run WHERE run.session_id = session.id"
        " AND run.pause_mode != 'paused' AND run.state NOT IN (SELECT value FROM json_each(?))) AS moving"
        " FROM session WHERE id NOT IN (SELECT session_id FROM stress_run WHERE session_id IS NOT NULL)"
        " ORDER BY rowid DESC",
        (json.dumps([*runs.FINAL, "needs_you"]),),
    )
    return [dict(row) for row in rows]


@router.get("/api/sessions/:id")
def show_session(r: Request) -> Any:
    session = runs.get_session(r.conn, r.params["id"])
    now = clock.now(r.conn, session.id)
    return {
        **vars(session),
        "runs": [
            {k: v for k, v in vars(run).items() if not k.endswith("_json")}
            for run in runs.in_session(r.conn, session.id)
        ],
        "clock": {"now": now, "shown": clock.show(now)},
        "faults": [
            {**dict(row), "match": json.loads(row["match_json"])}
            for row in r.conn.execute("SELECT * FROM fault WHERE session_id = ? ORDER BY rowid", (session.id,))
        ],
        "workers": [dict(w) for w in r.conn.execute("SELECT * FROM worker WHERE session_id = ?", (session.id,))],
        "breakers": breaker.states(r.conn, session.id),
        "stopped": settings.stopped(r.conn),
    }


@router.get("/api/events")
def list_events(r: Request) -> Any:
    return events.after(r.conn, r.query["session"], int(r.query.get("after", 0)))


@router.get("/api/runs/:id")
def show_run(r: Request) -> Any:
    return detail.run_page(r.conn, r.params["id"])


@router.get("/api/runs/:id/steps/:n")
def show_step(r: Request) -> Any:
    return detail.step_detail(r.conn, r.params["id"], int(r.params["n"]))


@router.get("/api/runs/:id/state")
def show_state(r: Request) -> Any:
    return detail.state_at(r.conn, r.params["id"], int(r.query["at"]) if r.query.get("at") else None)


@router.get("/api/blobs/:sha")
def show_blob(r: Request) -> Any:
    media, data = blobs.get(r.conn, r.params["sha"])
    # Text from outside is shown as text. A stored page must never run as one.
    return Raw(media if media == "application/json" else "text/plain", data)


# What the page may read of this repo: the lessons and the code they quote. Never data/, never a dot file.
SOURCES = {"docs": {".md"}, "lab": {".py", ".sql"}}


@router.get("/api/source")
def show_source(r: Request) -> Any:
    """One file, read only, as plain text. The path is checked after links and `..` are followed."""
    asked = r.query.get("path", "")
    if "\0" in asked:
        raise HttpError(404, "no such page")
    path = (paths.ROOT / asked).resolve()
    for folder, kinds in SOURCES.items():
        if path.is_relative_to(paths.ROOT / folder) and path.suffix in kinds and path.is_file():
            return Raw("text/plain", path.read_bytes())
    raise HttpError(404, f"no page {asked}")


PAUSE = {"play": "play", "pause": "paused", "step": "step", "phase": "phase"}
SIGNAL = {"kill_worker": "kill", "freeze_worker": "freeze", "thaw_worker": "thaw"}


@router.post("/api/runs/:id/control")
def control(r: Request) -> Any:
    run, action = runs.get(r.conn, r.params["id"]), r.body["action"]
    if action in ("stop_all", "start_all"):
        # Outside every run, and first of all: from now on nothing is claimed and nothing wakes.
        settings.put(r.conn, "stopped", "1" if action == "stop_all" else "0")
        words = (
            "Kill switch on: nothing new starts and nothing more is sent" if action == "stop_all" else "Kill switch off"
        )
        events.emit(r.conn, run.session_id, f"lab.{action}", words, actor="you", status="info")
    elif action in SIGNAL:
        supervisor.signal_worker(run.id, SIGNAL[action])
    elif run.state in runs.FINAL:
        raise HttpError(409, f"{run.id} is {run.state}")
    elif action in PAUSE:
        r.conn.execute("UPDATE run SET pause_mode = ? WHERE id = ?", (PAUSE[action], run.id))
    elif action == "cancel":
        cancel(r, run)
    else:
        raise ValueError(f"no action {action}")
    return {"ok": True, "stopped": settings.stopped(r.conn)}


def cancel(r: Request, run: runs.Run) -> None:
    """Only a request. A worker carries it out, because it must settle what is under way."""
    with db.tx(r.conn):
        r.conn.execute("UPDATE run SET cancel_requested = 1, pause_mode = 'play' WHERE id = ?", (run.id,))
        events.emit(
            r.conn, run.session_id, "run.cancel_asked", "Cancel asked", run_id=run.id, actor="you", status="info"
        )
        now = runs.get(r.conn, run.id)
        if now.state in ("parked", "needs_you"):
            r.conn.execute("UPDATE wait SET state = 'done' WHERE run_id = ?", (run.id,))
            r.conn.execute("UPDATE approval SET state = 'expired' WHERE run_id = ? AND state = 'open'", (run.id,))
            runs.change(r.conn, now, state="ready", wake_at=None, wait_reason=None)


@router.post("/api/runs/:id/fork")
def fork(r: Request) -> Any:
    new = replay.fork(
        r.conn, r.params["id"], int(r.body["step"]), r.body.get("guards"), r.body.get("drop_block"), r.body.get("edit"),
        r.body.get("changes"),
    )  # fmt: skip
    return {"run_id": new.id, "session_id": new.session_id}


@router.post("/api/runs/:id/replay")
def verify(r: Request) -> Any:
    return replay.verify(r.conn, r.params["id"])


@router.post("/api/messages")
def message(r: Request) -> Any:
    """`to` is a run, or the name of an agent. The bot has its own mailbox and takes its own mail."""
    to, text = r.body["to"], r.body["text"]
    run = next((x for x in runs.in_session(r.conn, r.body["session"]) if to in (x.id, x.agent)), None)
    bot = _part("lab.bot.api")
    if bot and hasattr(bot, "message") and (run is None or run.agent in bot.AGENTS):
        return bot.message(r.conn, r.body["session"], to, text)
    if run is None:
        raise HttpError(404, f"nobody called {to}")
    if run.state in runs.FINAL:
        raise HttpError(409, f"{run.id} is {run.state}")
    with db.tx(r.conn):
        approvals.tell(r.conn, run.id, "owner", f"OWNER: {text}", "owner")
        events.emit(r.conn, run.session_id, "owner.said", text, run_id=run.id, actor="you", status="info")
        run = runs.get(r.conn, run.id)
        if run.state == "parked":  # the owner's words are a reason to wake up
            r.conn.execute("UPDATE wait SET state = 'done' WHERE run_id = ?", (run.id,))
            runs.change(r.conn, run, state="ready", wake_at=None, wait_reason=None)
    return {"ok": True, "run_id": run.id}


@router.post("/api/clock/advance")
def advance(r: Request) -> Any:
    if r.body.get("to") == "next_wake":
        row = r.conn.execute(
            "SELECT min(wait.wake_at + coalesce(json_extract(session.settings_json, '$.clock_behind'), 0)) AS at"
            " FROM wait JOIN run ON run.id = wait.run_id JOIN session ON session.id = run.session_id"
            " WHERE wait.state = 'open' AND run.state = 'parked'"
        ).fetchone()
        if row["at"] is None:
            raise HttpError(409, "nothing is waiting for a time")
        now = clock.advance_to(r.conn, row["at"])
    else:
        now = clock.advance(r.conn, float(r.body["seconds"]))
    return {"now": now, "shown": clock.show(now)}


@router.post("/api/faults")
def arm(r: Request) -> Any:
    fault = faults.add(r.conn, r.body["session"], r.body["point"], r.body.get("match"), int(r.body.get("times", 1)))
    return {"id": fault}


@router.post("/api/approvals/:id")
def decide(r: Request) -> Any:
    return approvals.decide(
        r.conn, r.params["id"], r.body["decision"], r.body["args_hash"], answer=r.body.get("answer", "")
    )


@router.get("/api/world")
def world(r: Request) -> Any:
    session = r.query["session"]
    rows = client.world(r.conn, session, "all")
    return {
        "bank": {"account": rows["account"], "payments": rows["payment"], "keys": rows["idempotency"]},
        "mail": rows["outbox"],
        "texts": rows["text"],
        "orders": rows["orders"],
        "inbox": [m for m in rows["inbox"] if m["arrives_at"] <= clock.now(r.conn, session)],
        "on_the_way": [m for m in rows["inbox"] if m["arrives_at"] > clock.now(r.conn, session)],
        "documents": rows["document"],
        "suppliers": rows["supplier"],
        "breakers": breaker.states(r.conn, session),
        "note": "The bank, the mail and the people who answer are simulated.",
    }


@router.get("/api/volume/:run")
def show_volume(r: Request) -> Any:
    run = runs.get(r.conn, r.params["run"])
    if r.query.get("path"):
        text = volume.read(run.id, r.query["path"])
        if text is None:
            raise HttpError(404, f"no file {r.query['path']}")
        return {"path": r.query["path"], "text": text}
    return {
        "run_id": run.id,
        "state": volume.state(r.conn, run.id),
        "files": volume.listing(run.id),
        "checkpoints": volume.checkpoints(r.conn, run.id),
        "note": volume.HONEST,
    }


@router.post("/api/volume/:run/:action")
def change_volume(r: Request) -> Any:
    run, action = runs.get(r.conn, r.params["run"]), r.params["action"]
    if action != "checkpoint" and run.state == "running":
        raise HttpError(409, "A worker is using this disk. Press Pause first, then try again.")
    if action == "checkpoint":
        return {"id": volume.checkpoint(r.conn, run.session_id, run.id, run.step, "by hand")}
    if action == "sleep":
        return {"id": volume.sleep(r.conn, run.session_id, run.id, run.step)}
    if action == "wake":
        return volume.wake(r.conn, run.session_id, run.id, run.step) or {"state": "awake"}
    if action == "lose":
        volume.lose(r.conn, run.session_id, run.id)
        return {"state": "lost"}
    if action == "clone":
        new = replay.fork(r.conn, run.id, run.step)
        return {"run_id": new.id, "session_id": new.session_id}
    raise ValueError(f"no action {action}")


# --- plumbing ---


def _part(name: str) -> Any:
    """Another part of the app, if it is there."""
    if importlib.util.find_spec(name.rpartition(".")[0]) and importlib.util.find_spec(name):
        return importlib.import_module(name)
    return None


for _name in (
    "lab.bot.api", "lab.improve.api", "lab.traces.api", "lab.cockpit", "lab.monitor.api", "lab.stress.api",
    "lab.playground",
):  # fmt: skip
    if _module := _part(_name):
        router.include(_module.router)

LOCAL = ("127.0.0.1", "localhost", "[::1]")


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def do_GET(self) -> None:
        self._handle("GET")

    def do_POST(self) -> None:
        self._handle("POST")

    def do_PUT(self) -> None:
        self._handle("PUT")

    def _handle(self, method: str) -> None:
        url = urlsplit(self.path)
        raw = self.rfile.read(int(self.headers.get("Content-Length") or 0))
        if not self._is_local(url.path.startswith("/api/")):
            self._send(as_json({"error": "this app answers this computer only"}, 403))
            return
        if not url.path.startswith("/api/"):
            self._send(ui_file(url.path))
            return
        conn = db.reopen()
        try:
            body = json.loads(raw) if raw else {}
            query = dict(parse_qsl(url.query))
            if url.path == "/api/stream":
                self._stream(conn, query["session"], int(query.get("after", 0)))
                return
            self._send(router.call(Request(conn, method, unquote(url.path), query, {}, body, dict(self.headers))))
        except ValueError as error:
            self._send(as_json({"error": str(error)}, 400))
        except (BrokenPipeError, ConnectionResetError):
            pass
        except Exception as error:  # the page should show it, not hang
            self._send(as_json({"error": f"{type(error).__name__}: {error}"}, 500))
            raise
        finally:
            conn.close()

    def _is_local(self, api: bool) -> bool:
        """A web page elsewhere could point its own name at this address, or post to it. Refuse both. A page on
        another port of this computer is somebody else too; the browser says so in Sec-Fetch-Site."""
        if api and self.headers.get("Sec-Fetch-Site", "none") not in ("same-origin", "none"):
            return False
        host = (self.headers.get("Host") or "").rsplit(":", 1)[0]
        origin = self.headers.get("Origin")
        return host in LOCAL and (
            origin is None or (urlsplit(origin).hostname or "") in ("127.0.0.1", "localhost", "::1")
        )

    def _stream(self, conn: Any, session: str, after: int) -> None:
        """Server-sent events. The id of each is its number, so a browser that comes back asks from there."""
        after = max(after, int(self.headers.get("Last-Event-ID") or 0))
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Connection", "close")
        self.end_headers()
        self.close_connection = True
        quiet = time.monotonic()
        while True:
            page = events.after(conn, session, after)
            for event in page:
                after = event["seq"]
                self.wfile.write(f"id: {after}\ndata: {json.dumps(event, ensure_ascii=False)}\n\n".encode())
            if not page and time.monotonic() - quiet > 5:
                self.wfile.write(b": still here\n\n")  # also how we notice that the browser has gone
            if page or time.monotonic() - quiet > 5:
                self.wfile.flush()
                quiet = time.monotonic()
            time.sleep(0.05)

    def _send(self, answer: Raw) -> None:
        self.send_response(answer.status)
        text = answer.media.startswith("text/") or answer.media == "application/json"
        self.send_header("Content-Type", answer.media + ("; charset=utf-8" if text else ""))
        self.send_header("Content-Length", str(len(answer.body)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(answer.body)

    def log_message(self, format: str, *args: Any) -> None:
        pass


class Server(ThreadingHTTPServer):
    def handle_error(self, request: Any, client_address: Any) -> None:
        """A browser that closes a tab drops its lines. That is no error of ours; all others are printed."""
        if not isinstance(sys.exception(), (BrokenPipeError, ConnectionResetError)):
            super().handle_error(request, client_address)


def ui_file(path: str) -> Raw:
    dist = (paths.ROOT / "ui" / "dist").resolve()
    wanted = (dist / unquote(path).lstrip("/")).resolve()
    if not wanted.is_relative_to(dist) or not wanted.is_file():
        wanted = dist / "index.html"
    if not wanted.is_file():
        return Raw("text/plain", b"The UI is not built. The API is at /api/lessons.\n", 200)
    return Raw(mimetypes.guess_type(wanted.name)[0] or "application/octet-stream", wanted.read_bytes())


def main() -> None:
    global supervisor
    parser = argparse.ArgumentParser(description="Glassbox on this computer")
    parser.add_argument("--port", type=int, default=4700)
    port = parser.parse_args().port
    try:
        http = Server(("127.0.0.1", port), Handler)
    except OSError as error:
        sys.exit(f"Port {port} is taken ({error}). Try ./run --port {port + 1}")
    http.daemon_threads = True
    # A person needs a moment to see that a run is asleep before the clock jumps to its waking.
    try:
        supervisor = Supervisor(jump_after=3.0)
    except DataInUse as error:
        sys.exit(f"Glassbox is running already: {error}. For a second one, set GLASSBOX_DATA to another folder.")
    supervisor.start_services()
    fleet.signal_worker = supervisor.signal_worker
    unwatch = threading.Event()
    watcher = threading.Thread(target=alerts.watch, args=(unwatch,), daemon=True)
    watcher.start()
    threading.Thread(target=http.serve_forever, daemon=True).start()

    def stop(signum: int, frame: Any) -> None:
        raise KeyboardInterrupt

    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)  # a shell may start us with Ctrl-C ignored
    print(f"Glassbox: http://127.0.0.1:{http.server_address[1]}", flush=True)
    try:
        while True:
            supervisor.tick()
            time.sleep(0.05)
    except KeyboardInterrupt:
        print("\nStopping")
    finally:
        http.shutdown()
        unwatch.set()
        watcher.join(timeout=5)
        stress.shut_down()
        supervisor.stop()


if __name__ == "__main__":
    main()
