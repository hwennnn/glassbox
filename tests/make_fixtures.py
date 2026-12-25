"""Write ui-fixtures/*.json from real runs: `uv run python -m tests.make_fixtures [name]`. A few seconds, no server."""

import json
import os
import sys
import tempfile
from dataclasses import replace
from typing import Any

from lab import faults, paths
from lab.bot.ctx import Ctx
from lab.bot.owner import script
from lab.bot.view import bot_view
from lab.improve.view import improve_view
from lab.lessons import lesson_01 as l01
from lab.lessons import lesson_13 as l13
from lab.lessons import lesson_14 as l14
from lab.lessons import lesson_15 as l15
from lab.lessons import lesson_16 as l16
from lab.lessons import play as player
from lab.lessons.base import start
from lab.runs import get_session
from lab.supervisor import Supervisor
from lab.traces import blocks, explore, trace
from tests.many import play_into


def everything() -> Any:
    """One long chat with the acts of lessons 13 to 15, so that each part of the view has something in it."""
    acts = [l13._ask, l13._edit_and_ask, l13._stranger, l14._work_then_ask, l14._small_news, l14._order_twice]
    acts += [l14._first_one_wakes, l14._item_stands_still, l14._answer, l15._tell_account]
    acts += [l15._note(text) for text in l15.NOTES]
    acts += [l15._next_day, l15._said_twice, l15._next_day, l15._alicia, l15._three_days_pass, l15._pay]
    acts += [lambda owner: _unknown(owner), lambda owner: owner.edit("SOUL.md", "- Sign with your name.")]

    def setup(conn: Any, session: Any) -> list[str]:
        ids = l14._setup(conn, session)
        l15.nightly(Ctx(conn, session))
        return ids

    world = {**l14.LESSON.world, **l15.LESSON.world}
    settings = {**l15.LESSON.settings, "model_ms": 100}
    return replace(l15.LESSON, setup=setup, world=world, settings=settings, person=script(*acts))


def _unknown(owner: Any) -> None:
    faults.add(owner.conn, owner.ctx.session_id, "service_committed_no_reply", {"service": "texts"})
    owner.say("When will the wrapping paper come?")


def write(name: str, lesson: Any, variant: int, view: Any) -> None:
    def look(game: player.Play, out: Any, full: bool) -> None:
        value = view(Ctx(game.conn, get_session(game.conn, game.session_id)))
        home = str(paths.data_dir())
        text = json.dumps(value, indent=1, ensure_ascii=False)
        assert home not in text, "a path of this computer got into the fixture"
        (paths.ROOT / "ui-fixtures" / name).write_text(text + "\n")

    player._trace = look  # type: ignore[assignment]
    player.play(lesson, lesson.variants[variant], out=lambda _: None)


def traces() -> None:
    """The month close with a crash and a service that fails twice, then a few lessons beside it to explore."""
    faults_ = (
        ("service_committed_no_reply", {"service": "bank", "step": 11}, 1),
        ("error_500", {"service": "orders", "action": "get"}, 2),
    )
    with tempfile.TemporaryDirectory(prefix="glassbox-") as folder:
        os.environ["GLASSBOX_DATA"] = folder
        supervisor = Supervisor()
        try:
            supervisor.start_services()
            session_id, run_ids = start(supervisor.conn, replace(l01.LESSON, faults=faults_))
            player.Play(supervisor, l01.LESSON, session_id, run_ids).run()
            play_into(supervisor, (2, 2), (3, 2), (5, 2), (11, 4))
            by_line("trace.json", trace.of_run(supervisor.conn, run_ids[0]), "spans")
            by_line("blocks.json", blocks.of_run(supervisor.conn, run_ids[0]), "blocks", "calls")
            by_line("explore.json", explore.explore(supervisor.conn, {"limit": "40"}), "rows")
        finally:
            supervisor.stop()
            del os.environ["GLASSBOX_DATA"]


def by_line(name: str, value: dict[str, Any], *long: str) -> None:
    """One span or row on each line, or the file would be four times as long."""
    text = json.dumps({**value, **{key: f"<{key}>" for key in long}}, indent=1, ensure_ascii=False)
    for key in long:
        rows = ",\n  ".join(json.dumps(row, ensure_ascii=False) for row in value[key])
        text = text.replace(f'"<{key}>"', f"[\n  {rows}\n ]")
    (paths.ROOT / "ui-fixtures" / name).write_text(text + "\n")


if __name__ == "__main__":
    wanted = sys.argv[1:] or ["bot", "improve", "traces"]
    if "bot" in wanted:
        write("bot.json", everything(), 2, lambda ctx: bot_view(ctx, "pip"))
    if "improve" in wanted:
        write("improve.json", l16.LESSON, 1, improve_view)
    if "traces" in wanted:
        traces()
