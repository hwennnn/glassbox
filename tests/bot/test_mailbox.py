import pytest

from lab.bot import mailbox
from lab.bot.ctx import Refused
from tests.bot.conftest import wait


def ids(batch):
    return [mail["id"] for mail in batch[1]]


def test_fyis_wait_two_seconds_and_fold_into_one_batch(ctx, chat):
    chat_id, _ = chat
    mailbox.post(ctx, "a", "pip", "orders", "fyi", "114 packed")
    wait(ctx, 1)
    mailbox.post(ctx, "b", "pip", "orders", "fyi", "115 packed")
    assert mailbox.take(ctx, chat_id, "pip", 1) is None
    wait(ctx, 1)
    assert ids(mailbox.take(ctx, chat_id, "pip", 1)) == ["a", "b"]


def test_a_question_wakes_at_once_and_takes_the_fyis_along(ctx, chat):
    chat_id, _ = chat
    mailbox.post(ctx, "a", "pip", "orders", "fyi", "114 packed")
    mailbox.post(ctx, "q", "pip", "owner", "question", "how is it going?")
    assert ids(mailbox.take(ctx, chat_id, "pip", 1)) == ["a", "q"]


def test_the_same_batch_comes_back_until_it_is_acknowledged(ctx, chat):
    chat_id, _ = chat
    mailbox.post(ctx, "q1", "pip", "owner", "question", "one")
    first = mailbox.take(ctx, chat_id, "pip", 1)
    mailbox.post(ctx, "q2", "pip", "owner", "question", "two")  # came after the hand-over
    again = mailbox.take(ctx, chat_id, "pip", 1)
    assert again == first
    mailbox.acknowledge(ctx, chat_id, first[0], 1)
    mailbox.acknowledge(ctx, chat_id, first[0], 1)  # twice is fine
    assert ids(mailbox.take(ctx, chat_id, "pip", 1)) == ["q2"]


def test_an_old_reader_may_not_read_or_acknowledge(ctx, chat):
    chat_id, _ = chat
    mailbox.post(ctx, "q", "pip", "owner", "question", "one")
    delivery, _ = mailbox.take(ctx, chat_id, "pip", 1)
    assert ids(mailbox.take(ctx, chat_id, "pip", 2)) == ["q"]  # the new worker sees the same batch
    with pytest.raises(Refused, match="reader 1 is old"):
        mailbox.take(ctx, chat_id, "pip", 1)
    with pytest.raises(Refused):
        mailbox.acknowledge(ctx, chat_id, delivery, 1)
    assert ctx.row("SELECT state FROM delivery")["state"] == "open"


def test_posting_the_same_mail_twice_is_one_mail(ctx, chat):
    assert mailbox.post(ctx, "a", "pip", "x", "message", "hi")
    assert not mailbox.post(ctx, "a", "pip", "x", "message", "hi")
    assert len(ctx.rows("SELECT * FROM mail")) == 1
