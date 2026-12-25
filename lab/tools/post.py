"""Mail and texts. One can be looked up afterwards, the other cannot."""

from lab.tools.base import Args, Context, Result, Tool, params
from lab.tools.client import call, failed


def send_mail(ctx: Context, args: Args) -> Result:
    # The reference is ours, added by code. It is what makes the outbox searchable for this very call.
    reply = call(ctx, "mail", "send", {**args, "reference": ctx.op_id}, effect=True)
    if not reply.ok:
        return failed(reply, effect=True)
    # We believe the 200. Only the outbox knows if it is true; see lab/heal/evaluator.py.
    return _sent(args, reply.body.get("mail_id"))


def find_in_outbox(ctx: Context, args: Args) -> Result | None:
    """No keys here, so a blind retry is a second mail. Ask the outbox first.

    "Not there" is proof only if nothing of ours can still be on its way. This service handles a request at once,
    and a worker looks at its lease right before it sends. So what is left is small: a request that left a moment
    before. With a slow service we would have to wait out its longest delay before believing the outbox.
    """
    reply = call(ctx, "mail", "search", {"reference": ctx.op_id})
    if not reply.ok:
        return failed(reply, effect=True)
    if reply.body:
        return _sent(args, reply.body[0]["id"])
    return send_mail(ctx, args)


def send_text(ctx: Context, args: Args) -> Result:
    reply = call(ctx, "texts", "send", args, effect=True)
    if not reply.ok:
        return failed(reply, effect=True)
    return text_landed(ctx, args)


def text_landed(ctx: Context, args: Args) -> Result:
    return Result(f"200 OK. TEXT to {args['to']} handed to the network.", {"world": [f"text by {ctx.op_id}"]})


def nobody_knows(ctx: Context, args: Args) -> Result | None:
    """No key and no lookup. Trying again may send it twice, giving up may leave it unsent. Ask a person."""
    return None


def mail_landed(ctx: Context, args: Args) -> Result:
    return _sent(args, None)


def _sent(args: Args, mail: str | None) -> Result:
    text = f'200 OK. SENT mail to {args["to"]}: "{args["subject"]}"'
    return Result(text, {"mail_id": mail, "world": [f"outbox {mail}"] if mail else []})


TOOLS = [
    Tool(
        name="mail_send",
        description="Send one mail from the shop.",
        parameters=params(to="Address", subject="Subject", body="Text"),
        kind="effect",
        service="mail",
        perform=send_mail,
        reconcile=find_in_outbox,
        landed=mail_landed,
    ),
    Tool(
        name="text_send",
        description="Send one text message to a phone.",
        parameters=params(to="Phone number", body="Text"),
        kind="effect",
        service="texts",
        perform=send_text,
        reconcile=nobody_knows,
        landed=text_landed,
    ),
]
