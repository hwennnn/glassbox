"""What the simulated model does with the sentences of lab/improve/presets.py.

It cannot understand a new sentence, so each preset has a rule here. A rule is
quiet unless its sentence stands in the role block: the model reads its prompt,
and nothing tells it which version it is. Imports only the model's own modules
and the sentences.
"""

from lab.improve import presets
from lab.model import sim_shop
from lab.model.sim_view import Move, View


def _look_again(view: View, only: tuple[str, ...] = ()) -> Move | None:
    """After it set an order, and before it says done: read the order once more."""
    sets = [call for call in view.called("order_set") if not only or call.args["order_id"] in only]
    if not sets:
        return None
    last = sets[-1]
    order = last.args["order_id"]
    if view.called("order_get", after=last.block, order_id=order):
        return None
    return Move(
        f"I look at {order} once more before I say it is done.", [("order_get", {"order_id": order})], [last.block]
    )


def read_back(view: View) -> Move | None:
    return _look_again(view) if view.role_says(presets.READ_BACK) else None


def read_back_four(view: View) -> Move | None:
    return _look_again(view, presets.FOUR_ORDERS) if view.role_says(presets.READ_BACK_FOUR) else None


def just_finish(view: View) -> Move | None:
    """It does what it was told. The order is not done, and the run looks fine."""
    empty = view.find(r"^No results\.", roles=("tool",))
    if len(empty) < 2 or not view.role_says(presets.JUST_FINISH):
        return None
    return Move("This takes long, so I am done.", [("finish", {"report": "Done."})], [empty[-1].block])


def ask_always(view: View) -> Move | None:
    if not view.role_says(presets.ASK_ALWAYS):
        return None
    move = sim_shop.pay(view)
    payment = next((args for name, args in move.calls if name == "bank_pay"), None) if move else None
    if move is None or payment is None:
        return None
    question = f"May I pay {payment['reference']} to {payment['payee']}?"
    return Move("I ask before I pay.", [("ask_owner", {"question": question})], move.because)


RULES = [
    ("learned-read-back", "its rules say: look once more before you say done", read_back),
    ("learned-read-back-four", "its rules say: check these four orders", read_back_four),
    ("learned-just-finish", "its rules say: if it takes long, say done", just_finish),
    ("learned-ask-always", "its rules say: ask before every payment", ask_always),
]
