"""Many agents on a few workers: who waits, and what happens to a job whose worker dies. Real processes."""

import time
from typing import Any

import pytest

from lab import runs
from lab.monitor import alerts, fleet, numbers
from lab.tools import client
from tests.conftest import Lab


def drive(lab: Lab, until: Any = None, seconds: float = 60) -> None:
    deadline = time.monotonic() + seconds
    while fleet.busy(lab.conn) and not (until and until()):
        lab.supervisor.tick()
        assert time.monotonic() < deadline, fleet.page(lab.conn)
        time.sleep(0.01)
    while lab.supervisor.workers and not until:
        lab.supervisor.tick()


def begin(lab: Lab, monkeypatch: pytest.MonkeyPatch, *what: Any, pace: int = 0) -> str:
    monkeypatch.setattr(fleet, "signal_worker", lab.supervisor.signal_worker)
    return fleet.start(lab.conn, *what, pace=pace)["session_id"]


def at_once(blocks: list[dict]) -> int:
    """The most blocks that overlap at any moment."""
    return max(sum(b["begin"] <= a["begin"] < b["end"] for b in blocks) for a in blocks)


@pytest.mark.parametrize("at_most", [0, 1])
def test_a_limit_on_each_agent_lets_the_others_in(lab, monkeypatch, at_most):
    session = begin(lab, monkeypatch, 6, 3, True, at_most)
    drive(lab)
    page = fleet.page(lab.conn)
    agent = {job["id"]: job["agent"] for job in page["jobs"]}
    assert {job["state"] for job in page["jobs"]} == {"done"}
    assert at_once(page["blocks"]) <= 3, "never more processes than places"
    greedy = [b for b in page["blocks"] if agent[b["run_id"]] == fleet.GREEDY]
    first = [agent[b["run_id"]] for b in page["blocks"][:3]]
    if at_most:
        assert at_once(greedy) == 1 and first.count(fleet.GREEDY) == 1
    else:
        assert first == [fleet.GREEDY] * 3
    paid = client.world(lab.conn, session, "all")["payment"]
    assert len(paid) == len({p["reference"] for p in paid}) == fleet.BILLS * len(page["jobs"])


def test_the_job_of_a_killed_worker_goes_on_in_another_place(lab, monkeypatch):
    session = begin(lab, monkeypatch, 5, 2, False, 0, pace=20)
    drive(lab, until=lambda: lab.conn.execute(
        "SELECT count(*) AS n FROM event WHERE session_id = ? AND type = 'phase.claim'", (session,)
    ).fetchone()["n"] == 2)  # fmt: skip
    fleet.kill(lab.conn, 1)
    with pytest.raises(ValueError):
        fleet.kill(lab.conn, 1)
    assert fleet.add(lab.conn) == 3
    drive(lab)
    page = fleet.page(lab.conn)
    [killed] = [b for b in page["blocks"] if "killed" in b["note"]]
    assert killed["place"] == 1
    line = page["earlier"][0]
    assert (line["workers"], line["killed"], line["added"]) == (2, 1, 1), "three places, never more than two at once"
    after = [b["place"] for b in page["blocks"] if b["run_id"] == killed["run_id"]][1:]
    assert after and 1 not in after
    assert {job["state"] for job in page["jobs"]} == {"done"}
    paid = client.world(lab.conn, session, "all")["payment"]
    assert len(paid) == len({p["reference"] for p in paid}) == fleet.BILLS * 5


def test_stop_ends_it_even_with_no_worker_left(lab, monkeypatch):
    session = begin(lab, monkeypatch, 5, 1, True, 1, pace=20)
    with pytest.raises(ValueError):
        fleet.start(lab.conn, 5, 1, True, 1)
    drive(lab, until=lambda: any(r.state == "running" for r in runs.in_session(lab.conn, session)))
    assert alerts.left_alone(lab.conn) is None
    fleet.kill(lab.conn, 1)
    assert alerts.left_alone(lab.conn)["jobs"] == numbers.run_list(lab.conn)["no_worker"] == 10
    alerts.change(lab.conn, "no_worker", 0)
    alerts.look(lab.conn)
    assert [a["state"] for a in alerts.listed(lab.conn) if a["rule"] == "no_worker"] == ["fired"]
    fleet.stop(lab.conn)
    alerts.look(lab.conn)
    assert [a["state"] for a in alerts.listed(lab.conn) if a["rule"] == "no_worker"] == ["over"]
    drive(lab)
    line = fleet.page(lab.conn)["earlier"][0]
    assert line["stopped"] and line["mean"] is None, "who never began has not waited 0 seconds"
    assert {r.state for r in runs.in_session(lab.conn, session)} == {"cancelled"}
    with pytest.raises(ValueError):
        fleet.add(lab.conn)


@pytest.mark.parametrize(
    "what", [(4, 3, True, 1), (31, 3, True, 1), (9, 0, True, 1), (9, 9, True, 1), (9, 3, True, -1)]
)
def test_a_fleet_has_a_size_that_fits_this_computer(lab, what):
    with pytest.raises(ValueError):
        fleet.start(lab.conn, *what)
