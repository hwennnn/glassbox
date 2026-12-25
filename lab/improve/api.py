"""The improvement part of the HTTP API. See "The improvement view" in docs/ARCHITECTURE.md."""

from collections.abc import Callable
from typing import Any

from lab import model, runs
from lab.bot.ctx import Ctx, Refused
from lab.improve import candidate, cases, cluster, jobs, rollout
from lab.improve.presets import PRESETS
from lab.improve.view import improve_view
from lab.tools import client
from lab.web import HttpError, Request, Router

router = Router()


def _open(request: Request) -> Ctx:
    """The loop looks at all sessions. Its own events go to the one that asked, or to the newest."""
    session_id = request.query.get("session") or request.body.get("session")
    if not session_id:
        row = request.conn.execute("SELECT id FROM session ORDER BY rowid DESC LIMIT 1").fetchone()
        session_id = row["id"] if row else runs.create_session(request.conn).id
    return Ctx(request.conn, runs.get_session(request.conn, session_id))


def simulated(request: str) -> dict[str, Any]:
    """Always the free, simulated model: a gate with live calls would cost money at every press of a button."""
    reply = model.complete("sim", request)
    return {"raw": reply.raw, "text": reply.text, "calls": reply.calls}


def _act(request: Request, action: Callable[[Ctx], Any]) -> dict[str, Any]:
    ctx = _open(request)
    try:
        rollout.ensure_first(ctx)
        action(ctx)
    except Refused as no:
        raise HttpError(409, str(no)) from no
    return improve_view(ctx)


@router.get("/api/improve")
def show(request: Request) -> dict[str, Any]:
    return improve_view(_open(request))


@router.post("/api/improve/scan")
def scan(request: Request) -> dict[str, Any]:
    return _act(request, lambda ctx: cluster.scan(ctx, lambda session: client.world(ctx.db, session, "all")))


@router.post("/api/improve/cases")
def freeze(request: Request) -> dict[str, Any]:
    def action(ctx: Ctx) -> None:
        wanted = request.body["cluster_id"]
        found = next((group for group in cluster.clusters(ctx) if group["id"] == wanted), None)
        if found is None:
            raise Refused(f"there is no cluster {wanted}")
        if not cluster.worth_a_fix(found):
            raise Refused("seen once, and no money lost: that is an incident, not a class of failure yet")
        cases.freeze_cluster(ctx, found)
        # What goes right today is frozen along with it. Without that, a change that breaks it looks free.
        cases.freeze_ordinary_work(ctx)

    return _act(request, action)


@router.post("/api/improve/candidates")
def propose(request: Request) -> dict[str, Any]:
    body = request.body
    if "preset" in body:
        if body["preset"] not in PRESETS:
            raise HttpError(404, f"presets are {', '.join(PRESETS)}")
        body = PRESETS[body["preset"]]
    level, predicts = body.get("level", "rule_text"), body.get("predicts", "")
    return _act(
        request,
        lambda ctx: candidate.propose(ctx, body["title"], body.get("cluster_id"), body["change"], level, predicts),
    )


@router.post("/api/improve/gate")
def judge(request: Request) -> dict[str, Any]:
    """`noise`, `seed` and `trials` are optional. Without them the session's settings count, and then: no noise."""
    asked = {name: request.body[name] for name in ("noise", "seed", "trials") if name in request.body}
    return _act(request, lambda ctx: candidate.judge(ctx, request.body["candidate_id"], simulated, **asked))


@router.get("/api/improve/tries")
def tries(request: Request) -> list[dict[str, Any]]:
    """Every call the gate made for one candidate, or for one case of it. The refs open as blobs."""
    return candidate.tries(_open(request), request.query["candidate_id"], request.query.get("case_id"))


@router.post("/api/improve/work")
def work(request: Request) -> dict[str, Any]:
    """Eight new small jobs, so that a canary has something to do. Each draws its version."""
    return _act(request, jobs.more)


@router.post("/api/improve/canary")
def canary(request: Request) -> dict[str, Any]:
    return _act(request, lambda ctx: rollout.canary(ctx, request.body["candidate_id"], float(request.body["share"])))


@router.post("/api/improve/live")
def live(request: Request) -> dict[str, Any]:
    return _act(request, lambda ctx: rollout.go_live(ctx, request.body["candidate_id"]))


@router.post("/api/improve/rollback")
def rollback(request: Request) -> dict[str, Any]:
    return _act(request, lambda ctx: rollout.roll_back(ctx, request.body.get("why", "the owner asked")))
