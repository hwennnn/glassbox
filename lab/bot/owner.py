"""The owner of the bot, played by a script. The same acts a person has as buttons on the screen."""

from collections.abc import Callable
from typing import Any

from lab import clock, runs
from lab.bot import api, chat, home, mailbox
from lab.bot.ctx import Ctx

Act = Callable[["Owner"], None]


class Owner:
    def __init__(self, play: Any):
        self.play, self.conn = play, play.conn
        self.ctx = Ctx(play.conn, runs.get_session(play.conn, play.session_id))
        self.chat = self.ctx.row("SELECT * FROM chat WHERE session_id=? ORDER BY rowid LIMIT 1", play.session_id)

    def say(self, text: str) -> None:
        api.say(self.ctx, self.chat, text)

    def edit(self, path: str, add: str) -> None:
        """Add a line to a file of the home, as with any editor. Nobody tells the bot."""
        text = home.read(self.chat["home"], path).rstrip("\n") + f"\n{add}\n"
        home.write(self.ctx, self.chat["id"], self.chat["home"], path, text, "owner")
        self.ctx.emit("bot.file_edited", "owner", f"{path}: added '{add}'")

    def mail_from(self, sender: str, text: str, type: str = "fyi") -> None:
        """Somebody else writes to the bot."""
        mailbox.post(self.ctx, self.ctx.new_id("mail"), self.chat["agent"], sender, type, text, "untrusted")

    def compact(self) -> None:
        api.ask_compaction(self.ctx, self.chat)

    def days_later(self, days: float) -> None:
        clock.advance(self.conn, days * clock.DAY)

    def wake(self) -> None:
        chat.wake_for_mail(self.ctx)


def script(*acts: Act) -> Callable[[Any], bool]:
    """One act each time everything has come to rest."""

    def person(play: Any) -> bool:
        for number, act in enumerate(acts):
            if not play.did(f"act {number}"):
                act(Owner(play))
                return True
        return False

    return person
