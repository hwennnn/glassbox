"""The routes of the monitor, the alerts and the fleet. The server includes this router (lab/server.py)."""

from typing import Any

from lab.monitor import alerts, fleet, numbers
from lab.web import Request, Router

router = Router()


@router.get("/api/monitor")
def show_monitor(r: Request) -> Any:
    return numbers.monitor(r.conn, r.query)


@router.get("/api/monitor/runs")
def show_runs(r: Request) -> Any:
    return numbers.run_list(r.conn)


@router.get("/api/alerts")
def show_alerts(r: Request) -> Any:
    return {
        "need": alerts.need(r.conn),
        "fired": alerts.fired(r.conn),
        "rules": alerts.rules(r.conn),
        "alerts": alerts.listed(r.conn),
    }


@router.post("/api/alerts/:id/seen")
def see_alert(r: Request) -> Any:
    alerts.seen(r.conn, r.params["id"])
    return {"fired": alerts.fired(r.conn)}


@router.put("/api/alerts/rules/:id")
def change_rule(r: Request) -> Any:
    alerts.change(r.conn, r.params["id"], r.body.get("threshold"), r.body.get("on"))
    return {"rules": alerts.rules(r.conn)}


@router.get("/api/fleet")
def show_fleet(r: Request) -> Any:
    return fleet.page(r.conn)


@router.post("/api/fleet")
def start_fleet(r: Request) -> Any:
    b = r.body
    return fleet.start(r.conn, int(b["agents"]), int(b["workers"]), bool(b.get("greedy")), int(b.get("at_most", 1)))


@router.post("/api/fleet/stop")
def stop_fleet(r: Request) -> Any:
    fleet.stop(r.conn)
    return {"ok": True}


@router.post("/api/fleet/limit")
def limit_fleet(r: Request) -> Any:
    fleet.limit(r.conn, int(r.body["at_most"]))
    return {"ok": True}


@router.post("/api/fleet/workers")
def add_worker(r: Request) -> Any:
    return {"n": fleet.add(r.conn)}


@router.post("/api/fleet/workers/:n/kill")
def kill_worker(r: Request) -> Any:
    fleet.kill(r.conn, int(r.params["n"]))
    return {"ok": True}
