from collections.abc import Callable

import pytest

from lab import clock, runs
from lab.bot import home
from lab.bot.ctx import Ctx


@pytest.fixture
def make(conn) -> Callable[..., Ctx]:
    """A session with some guards off: make(receipts=False)."""
    return lambda **guards: Ctx(conn, runs.create_session(conn, guards=guards))


@pytest.fixture
def ctx(make) -> Ctx:
    return make()


@pytest.fixture
def chat(ctx, tmp_path):
    """(chat id, home folder)"""
    return new_chat(ctx, tmp_path)


def new_chat(ctx, tmp_path):
    folder = str(tmp_path / f"home-{ctx.session_id}")
    home.create(folder, "Pip")
    ctx.db.execute(
        "INSERT INTO chat (id, session_id, agent, name, home, created_at) VALUES (?,?,'pip','Pip',?,?)",
        (f"chat-{ctx.session_id}", ctx.session_id, folder, ctx.now()),
    )
    for path in home.FILES:
        home.note_version(ctx, f"chat-{ctx.session_id}", path, home.read(folder, path), "start")
    return f"chat-{ctx.session_id}", folder


def wait(ctx: Ctx, seconds: float) -> None:
    clock.advance(ctx.db, seconds)
