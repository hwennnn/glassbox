"""How the three simulated roles work. Each sees its own prompt and nothing else.

The two believable mistakes of a new session. It looks at the orders first, but no order says whether a mail went out,
so it writes that mail again. And when a note sounds finished, it is finished: it reads what was done, sees nothing
that is open, and says that the job is done.
"""

import re
from typing import Any

from lab.model.sim_view import Move, View

ITEM = r"(ORD-\d+), write to (\S+@[\w.-]+\w)"


def _task(view: View) -> tuple[int, str]:
    hit = view.last(r"^TASK: ([\s\S]+)")
    return (hit.block, hit[1]) if hit else (0, "")


def _told(view: View, pattern: str) -> list:
    return view.find(pattern, roles=("system",))


def _open_the_list(view: View) -> Move | None:
    block, goal = _task(view)
    named = re.search(r"\bD-\d+", goal)
    if named is None or view.called("doc_read"):
        return None
    return Move(f"I open the list {named[0]}.", [("doc_read", {"document_id": named[0]})], [block])


# --- planner ---


def plans(view: View) -> Move | None:
    block, goal = _task(view)
    rows = view.find(ITEM, roles=("tool",))
    if not rows:
        return _open_the_list(view)
    args = {
        "contract": ['Each order on the list has the status "moved".', "It was read back from the order itself."],
        "items": [f"{row[1]}, write to {row[2]}" for row in rows],
    }
    words = f"{len(rows)} orders. I write down what done means, and one item for each."
    return Move(words, [("plan_write", args)], [block, rows[0].block])


# --- worker ---


def _moved(view: View) -> dict[str, int]:
    """order -> the block that says it is moved: the plan, the end of an old chat, or its own work."""
    found = {hit[1]: hit.block for hit in _told(view, r"\[done\] (ORD-\d+)")}
    found |= {hit[1]: hit.block for hit in _told(view, r"(ORD-\d+) is moved")}
    found |= {hit[1]: hit.block for hit in view.find(r"^ORDER (ORD-\d+) .*\| moved \|", roles=("tool",))}
    return found | {hit[1]: hit.block for hit in view.find(r"^200 OK\. ORDER (ORD-\d+) updated", roles=("tool",))}


def _list(view: View) -> dict[str, tuple[int, str]]:
    """order -> (block, address), from the plan or from the document."""
    return {hit[1]: (hit.block, hit[2]) for hit in _told(view, r"\] " + ITEM) + view.find(ITEM, roles=("tool",))}


def _steps(view: View) -> tuple[int, int, int]:
    hit = view.last(r"This is step (\d+) of at most (\d+)")
    return (hit.block, int(hit[1]), int(hit[2])) if hit else (0, 1, 99)


def note_sounds_finished(view: View) -> Move | None:
    note = _told(view, r"^NOTE\n(.*are moved.*)")
    if not note or _told(view, r"^THE PLAN") or view.calls:
        return None
    words = "The note says that the orders are moved. So this job is done."
    return Move(words, [("finish", {"report": "The orders are moved."})], [note[0].block])


def opens_the_list(view: View) -> Move | None:
    return None if _list(view) else _open_the_list(view)


def time_is_up(view: View) -> Move | None:
    """Only a session that was told to leave a note leaves one. How good it is depends on what it was told."""
    block, step, most = _steps(view)
    orders, moved = _list(view), _moved(view)
    left = [order for order in orders if order not in moved]
    done = ", ".join(order for order in orders if order in moved)
    if left and view.role_says("the exact next step") and step >= most - 1:  # it would not end another one
        nxt = f'{left[0]}. Write to {orders[left[0]][1]}, then set it to "moved"'
        note, because = f"DONE: {done}.\nBLOCKED: nothing.\nNEXT: {nxt}.", [block, orders[left[0]][0]]
    elif left and view.role_says("write a note for the next one") and step >= most:
        note, because = f"{done} are moved. Good progress.", [block]
    else:
        return None
    return Move("My shift ends here. I leave a note.", [("note_write", {"note": note})], because)


def looks_first(view: View) -> Move | None:
    """An order can tell whether it is moved, so every session asks before it does anything."""
    moved = _moved(view)
    todo = {order: block for order, (block, _) in _list(view).items() if order not in moved}
    todo = {order: block for order, block in todo.items() if not view.called("order_get", order_id=order)}
    if not todo:
        return None
    words = "I look first. Some of them may be moved already."
    return Move(words, [("order_get", {"order_id": order}) for order in todo], [min(todo.values())])


def next_order(view: View) -> Move | None:
    """Write to the supplier, then move the order. The order cannot tell whether a mail went out."""
    orders, moved = _list(view), _moved(view)
    again = {hit[1] for hit in _told(view, r"\[open again\] (ORD-\d+)")}
    changed = [call.args["order_id"] for call in view.called("order_set")]
    before = f"{changed[-1]} is moved. " if changed and changed[-1] in moved else ""
    for order, (block, address) in orders.items():
        now = view.last(rf"^ORDER {order} \| .+? \| .+? \| (.+?) \| version (\d+)", roles=("tool",))
        if order in moved or now is None:
            continue
        subject = f"New courier for {order}"
        if order not in again and not view.called("mail_send", subject=subject):
            body = f"From April, North Quay Couriers pick up {order}. Please pack it for them."
            mail = ("mail_send", {"to": address, "subject": subject, "body": body})
            return Move(f"{before}Now {order}. I tell the supplier.", [mail], [block, now.block])
        change: dict[str, Any] = {"order_id": order, "status": "moved", "expect_version": int(now[2])}
        calls = [("order_set", change)]
        if _told(view, r"^THE PLAN"):
            calls.append(("item_done", {"item": order}))
        words = "The supplier has heard of it before. " if order in again else ""
        return Move(f'{words}I set {order} to "moved".', calls, [block, now.block])
    return None


def says_done(view: View) -> Move | None:
    because = sorted({*_moved(view).values(), _task(view)[0]})
    return Move(
        "As far as I can see, every order is moved.", [("finish", {"report": "All orders are moved."})], because
    )


# --- checker ---


def looks(view: View) -> Move | None:
    todo = [hit for hit in _told(view, r"^- " + ITEM) if not view.called("order_get", order_id=hit[1])]
    if not todo:
        return None
    return Move("I look at every order myself.", [("order_get", {"order_id": hit[1]}) for hit in todo], [todo[0].block])


def judges(view: View) -> Move | None:
    rows = view.find(r"^ORDER (ORD-\d+) \| .+? \| .+? \| (.+?) \| version (\d+)", roles=("tool",))
    lines = [f'{"PASS" if row[2] == "moved" else "FAIL"} {row[1]} | it is "{row[2]}", version {row[3]}' for row in rows]
    because = [hit.block for hit in [*_told(view, r"^CONTRACT"), *rows]]
    return Move("I have seen all of them.", [("verdict", {"lines": lines})], because)


BOOKS = {
    "You plan a job for others": [("make-a-plan", "somebody else will do it, so it writes it down", plans)],
    "You work one shift": [
        ("note-sounds-finished", "a note says what is moved, and nothing says what is open", note_sounds_finished),
        ("open-the-list", "it does not know which orders there are", opens_the_list),
        ("time-is-up", "it is the last step, and somebody comes after it", time_is_up),
        ("look-first", "there are orders it has not looked at", looks_first),
        ("next-order", "an order is not moved yet, as far as it can see", next_order),
        ("all-done", "nothing is open that it can see", says_done),
    ],
    "You check the work of somebody else": [
        ("look-myself", "there are orders it has not looked at", looks),
        ("say-what-i-saw", "it has looked at all of them", judges),
    ],
}
RULES = [
    (name, words, lambda view, rule=rule, role=role: rule(view) if view.role_says(role) else None)
    for role, rules in BOOKS.items()
    for name, words, rule in rules
]
