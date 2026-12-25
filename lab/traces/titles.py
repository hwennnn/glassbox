"""Every title of a trace, in one place, so that the chat, the tree and the table say the same.

Past tense for what is over, "-ing" for what is not. The words come from the recorded call, never from the model's
own story about it: that is a field of its own (`says`).
"""

import re
from typing import Any

from lab import clock

Op = dict[str, Any]  # tool, args, status, how

# tool: (done, under way, done many times). A name in braces is an argument of the call.
WORDS: dict[str, tuple[str, str, str]] = {
    "bank_pay": ("Paid {payee} {amount}", "paying {payee} {amount}", "Paid {n} invoices"),
    "bank_refund": ("Took back: {payee} {amount}", "taking back {payee} {amount}", "Took back {n} payments"),
    "van_book": ("Booked the van {van_id}", "booking the van {van_id}", "Booked {n} vans"),
    "van_free": ("Gave back the van {van_id}", "giving back the van {van_id}", "Gave back {n} vans"),
    "mail_send": ("Mailed {to}", "mailing {to}", "Sent {n} mails"),
    "text_send": ("Texted {to}", "texting {to}", "Sent {n} texts"),
    "message_send": ("Texted {to}", "texting {to}", "Sent {n} texts"),
    "inbox_list": ("Looked at the inbox", "looking at the inbox", "Looked at the inbox {n} times"),
    "inbox_read": ("Read mail {mail_id}", "reading mail {mail_id}", "Read {n} mails"),
    "doc_read": ("Read document {document_id}", "reading document {document_id}", "Read {n} documents"),
    "doc_search": ('Searched for "{query}"', 'searching for "{query}"', "Searched {n} times"),
    "supplier_list": ("Looked up the suppliers", "looking up the suppliers", "Looked up the suppliers {n} times"),
    "order_get": ("Looked at order {order_id}", "looking at order {order_id}", "Looked at {n} orders"),
    "order_set": ("Set order {order_id}: {status}", "setting order {order_id}: {status}", "Changed {n} orders"),
    "file_append": ("Wrote a line in {path}", "writing a line in {path}", "Wrote {n} lines"),
    "file_read": ("Read {path}", "reading {path}", "Read {n} files"),
    "history_search": ('Looked back for "{query}"', 'looking back for "{query}"', "Looked back {n} times"),
    "plan_set": ("Made a plan", "making a plan", "Changed the plan {n} times"),
    "wait": ("Went to sleep: {reason}", "going to sleep: {reason}", "Went to sleep"),
    "ask_owner": ("Asked you: {question}", "asking you: {question}", "Asked you {n} things"),
    "finish": ("Said it was finished", "saying it is finished", "Said it was finished"),
    "say": ("Answered: {text}", "answering: {text}", "Said {n} things"),
    "start_worker": ("Gave a worker a job: {title}", "giving a worker a job: {title}", "Started {n} workers"),
    "tell_worker": ("Told the worker: {text}", "telling the worker: {text}", "Told workers {n} things"),
    "wait_for": ("Waited for something", "waiting for something", "Set {n} waits"),
    "item_create": ("Noted a job: {title}", "noting a job: {title}", "Noted {n} jobs"),
    "item_status": ("Marked {item_id} as {status}", "marking {item_id} as {status}", "Updated {n} jobs"),
    "item_ask": ("Asked you: {question}", "asking you: {question}", "Asked you {n} things"),
    "remember": ("Remembered {key}", "remembering {key}", "Remembered {n} things"),
    "memory_rewrite": ("Rewrote its memory", "rewriting its memory", "Rewrote its memory"),
}
# What a step is named after when it did several things: the first of these that it did.
WEIGHT = [
    "bank_refund", "bank_pay", "van_book", "van_free",
    "order_set", "mail_send", "text_send", "say", "ask_owner", "item_ask", "finish", "wait",
    "start_worker", "tell_worker", "memory_rewrite", "remember", "item_status", "item_create",
]  # fmt: skip
# Which part of the world, or of the agent, a tool belongs to. It picks the colour, and it is the filter "kind".
AREA = {
    "bank_refund": "bank", "van_book": "orders", "van_free": "orders",
    "bank_pay": "bank", "mail_send": "mail", "text_send": "texts", "inbox_list": "mail", "inbox_read": "mail",
    "doc_read": "documents", "doc_search": "documents", "supplier_list": "suppliers", "order_get": "orders",
    "order_set": "orders", "file_append": "disk", "file_read": "disk", "ask_owner": "people", "item_ask": "people",
    "say": "people", "remember": "memory", "memory_rewrite": "memory", "history_search": "memory",
}  # fmt: skip
EFFECTS = (
    "bank_pay",
    "bank_refund",
    "van_book",
    "van_free",
    "mail_send",
    "text_send",
    "order_set",
    "say",
)  # when one of these is cut, nobody knows
# Where a worker can be cut (the fault points of lab/faults.py), as the end of "Worker 1 was killed ...".
CUT = {
    "before_intent": "before it wrote down what it was about to do",
    "after_intent": "after it wrote down what it was about to do, before it sent anything",
    "after_last_look": "right before it sent the request",
    "service_committed_no_reply": "after the other side did it, before it heard back",
    "reply_not_saved": "after it heard back, before it wrote that down",
    "after_result": "after it wrote down the result",
    "mid_compaction": "with the summary in hand, before it saved it",
    "before_checkpoint": "after the work, before it saved the step",
    "after_claim_pause": "right after it took the run",
}
# How an unknown was settled. The key is what lab/ops.py writes in `how`.
FOUND_OUT = {
    "settle unknown": "asked the bank again with the same key",
    "settle refund": "asked the bank again to pay it back, with the same key",
    "settle refund, new key": "asked for the money back with a new key, so the bank could not know an earlier try",
    "settle refund, late": "looked at the bank first, because it had forgotten the key",
    "settle unknown, new key": "sent the payment with a new key, so the bank could not know an earlier try",
    "settle unknown, late": "looked at the bank first, because it had forgotten the key",
    "find in outbox": "looked in the outbox",
    "swap again": "looked at the version of the order",
    "a person said it happened": "the answer was that it arrived",
    "a person said it did not happen, so it was done now": "the answer was that it had not arrived, so it was sent now",
    "a read: just asked again": "a read, so it was just asked again",
}


def settled(how: str | None, keys: bool, late: bool) -> str | None:
    """The engine writes one word for three ways to settle a payment. The guard and the time say which it was."""
    if how not in ("settle unknown", "settle refund"):
        return how
    return f"{how}, new key" if not keys else f"{how}, late" if late else how


def tool(op: Op) -> str:
    """One call. The status decides the form."""
    name, status = op["tool"], op["status"]
    if name == "say" and _args(op["args"]).get("text") == "NO_REPLY":
        return "Looked, and stayed silent"
    done, doing, _ = WORDS.get(name, (f"Used {name}", f"using {name}", ""))
    given = _args(op["args"])
    before = {
        "unknown": "No answer yet: ",
        "refused": "Was refused: ",
        "waiting": "Asked first: ",
        "failed": "Did not work: ",
        "running": "Now: ",
    }.get(status)
    if op.get("cut") and status == "failed":
        before = "Never got to: "
    title = before + _fill(doing, given) if before else _fill(done, given)
    how = op.get("how")
    return f"{title} ({FOUND_OUT.get(how, how)})" if how else title


def main_op(ops: list[Op]) -> Op | None:
    """The call that a step is named after."""
    return min(ops, key=lambda op: WEIGHT.index(op["tool"]) if op["tool"] in WEIGHT else len(WEIGHT), default=None)


def step(ops: list[Op], says: str, status: str, read_back: bool, no_money: bool = False) -> str:
    """A step is named after the thing in it that matters most."""
    if no_money and not ops:
        return "Stopped before the call: no money left"
    if read_back:
        settled = next((op for op in ops if op.get("how")), None)
        if settled:
            words = str(FOUND_OUT.get(settled["how"], settled["how"]))
            return f"{words[0].upper()}{words[1:]}, then went on"
        same = step(ops, says, "done", False) if ops else "what was saved"
        return f"Read back: {same[0].lower()}{same[1:]}"
    if not ops:
        if status in ("failed", "unknown"):
            return "Asked the model and got no answer"
        return f"Answered: {short(says, 60)}" if says else "Worked"
    main = main_op(ops)
    if main and main["tool"] in WEIGHT:
        return _group([op for op in ops if op["tool"] == main["tool"]])
    names = list(dict.fromkeys(op["tool"] for op in ops))
    parts = [_group([op for op in ops if op["tool"] == name]) for name in names[:3]]
    return ", ".join([parts[0], *(part[0].lower() + part[1:] for part in parts[1:])])


def _group(ops: list[Op]) -> str:
    done = [op for op in ops if op["status"] in ("done", "read_back")]
    if len(done) < 2:
        # One, or none that worked. If one failed and one worked, the step is named after the one that worked.
        return tool({**(done or ops)[0], "how": None})
    many = WORDS.get(ops[0]["tool"], ("", "", ""))[2] or f"Used {ops[0]['tool']} {{n}} times"
    title = many.format(n=len(done))
    if ops[0]["tool"] == "bank_pay":
        title += f", {money(sum(_pence(op) for op in done))}"
    return title


def ended(marks: list[str], status: str, retries: int) -> str:
    """How it ended, in a word or two, for a table."""
    if "killed" in marks or "frozen" in marks:
        return "worker killed" if "killed" in marks else "worker frozen"
    if "new_key" in marks:
        return "sent again, with a new key"
    if status in ("failed", "unknown", "waiting", "refused", "running"):
        return {"unknown": "nobody knows yet", "waiting": "waits for you"}.get(status, status)
    if "check_failed" in marks:
        return "done, but the check said no"
    if status == "read_back":
        return "recovered"
    more = ["one retry" if retries == 1 else f"{retries} retries"] if retries else []
    more += ["spilled"] if "spilled" in marks else []
    more += ["then slept"] if "slept" in marks else []
    return ", ".join(["done", *more])


# --- the lines between the steps ---


def killed(worker: str, point: str | None, by_you: bool) -> str:
    if by_you:
        return f"{who(worker)} was killed, by you"
    return f"{who(worker)} was killed" + (f", {CUT[point]}" if point in CUT else "")


def took_over(worker: str, before: str, saved_step: int | None) -> str:
    where = f"from the save after step {saved_step}" if saved_step else "from the start"
    return f"{who(worker)} took over from {who(before).lower()}, {where}"


def slept(seconds: float, woke_at: float, by: str) -> str:
    return f"Slept {span_of(seconds)}. Woke on {clock.show(woke_at)}, {by}"


def woken_by(summary: str) -> str:
    """From the recorded words of the scheduler (lab/scheduler.py)."""
    mail = re.match(r"WOKE: the mail (\S+) from (\S+) came", summary)
    return f"by mail {mail[1]} from {mail[2]}" if mail else "by its own timer"


def asked(shown: str) -> str:
    return f"Asked you: {short(shown, 90)}"


def answered(state: str, by: str = "owner") -> str:
    words = {
        "approved": "You said yes",
        "denied": "You said no",
        "expired": "The answer came too late",
        "landed": "You said it arrived",
        "not_landed": "You said it had not arrived",
        "answered": "You answered",
    }.get(state, state)
    return words.replace("You ", "The test ", 1) if by == "test" else words


def who(worker: str) -> str:
    return f"Worker {worker.removeprefix('w-')}"


# --- small helpers ---


def money(pence: Any) -> str:
    return f"£{pence / 100:,.2f}" if isinstance(pence, int | float) else str(pence)


def span_of(seconds: float) -> str:
    """Two units are enough: 2 days 23 hours, 1 min 42 s. Rounded to the smaller of the two."""
    units = ((86400, "day", "days"), (3600, "hour", "hours"), (60, "min", "min"), (1, "s", "s"))
    big = next((i for i, (size, *_) in enumerate(units) if seconds >= size), 3)
    small = units[min(big + 1, 3)][0]
    left, parts = round(seconds / small) * small, []
    for size, one, many in units:
        n, left = divmod(left, size)
        if n:
            parts.append(f"{n} {one if n == 1 else many}")
    return " ".join(parts) or "0 s"


def short(text: str, length: int = 60) -> str:
    line = " ".join(str(text).split())
    return line if len(line) <= length else line[: length - 1].rstrip() + "…"


def _pence(op: Op) -> float:
    amount = op["args"].get("amount") if isinstance(op["args"], dict) else None
    return amount if isinstance(amount, int | float) else 0


def _args(args: Any) -> dict[str, str]:
    """A model can leave out an argument or invent one. A title must survive that."""
    given = args if isinstance(args, dict) else {}
    words = {key: short(value, 48) for key, value in given.items()}
    if "amount" in given:
        words["amount"] = money(given["amount"])
    if "goal" in given and "title" not in given:
        words["title"] = short(given["goal"], 48)
    return words


def _fill(pattern: str, given: dict[str, str]) -> str:
    return re.sub(r"\{(\w+)\}", lambda m: given.get(m[1], "?"), pattern)
