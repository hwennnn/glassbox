"""Paying. The one tool whose service knows a retry when it sees one, for a day."""

from lab import clock, journal
from lab.context.pins import money
from lab.db import new_id
from lab.tools.base import Args, Context, Result, Tool, params
from lab.tools.client import call, failed

KEY_LIFE = clock.DAY


def idempotency_key(ctx: Context) -> str:
    # The key names the intended action, not the attempt, so every attempt has the same one.
    if ctx.session.on("idempotency_keys"):
        return ctx.op_id
    return new_id(ctx.conn, "try-")  # the mistake: a new key for each try


def pay(ctx: Context, args: Args) -> Result:
    reply = call(ctx, "bank", "pay", args, key=idempotency_key(ctx), effect=True)
    if not reply.ok:
        return failed(reply, effect=True)
    return _paid(args, reply.body.get("payment_id"), reply.body.get("seen_before", False))


def settle_unknown(ctx: Context, args: Args) -> Result | None:
    """The same key again is safe, but only while the bank remembers it. After that, look first."""
    first_try = min(entry.at for entry in journal.of(ctx.conn, ctx.run.id, ctx.op_id))
    key_forgotten = clock.now(ctx.conn, ctx.session.id) - first_try >= KEY_LIFE
    if key_forgotten and ctx.session.on("idempotency_keys"):
        found = _lookup(ctx, args)
        if found is not None:
            return found
    return pay(ctx, args)


def _lookup(ctx: Context, args: Args) -> Result | None:
    reply = call(ctx, "bank", "lookup", {"reference": args["reference"]})
    if not reply.ok:
        return failed(reply, effect=True)
    for payment in reply.body:
        if payment["amount"] == args["amount"] and payment["iban"] == args["iban"]:
            return _paid(args, payment["id"], True)
    return None


def _paid(args: Args, payment: str | None, seen_before: bool) -> Result:
    ref, payee, amount = args["reference"], args["payee"], money(args["amount"])
    return Result(
        f"200 OK. PAID {ref}: {amount} to {payee}.",
        {
            "payment_id": payment,
            "seen_before": seen_before,
            "world": [f"payment {payment}"] if payment else [],
            "pins": {f"invoice {ref}": f"PAID {ref} | {payee} | {amount}"},
        },
    )


def refund(ctx: Context, args: Args) -> Result:
    """The opposite of a payment. It has a key too: money that comes back twice is as wrong as money that goes twice."""
    reply = call(ctx, "bank", "refund", args, key=idempotency_key(ctx), effect=True)
    if not reply.ok:
        return failed(reply, effect=True)
    return _refunded(args)


def settle_refund(ctx: Context, args: Args) -> Result | None:
    """As for a payment: ask again with the same key, or look first when the bank has forgotten it."""
    first_try = min(entry.at for entry in journal.of(ctx.conn, ctx.run.id, ctx.op_id))
    if clock.now(ctx.conn, ctx.session.id) - first_try >= KEY_LIFE and ctx.session.on("idempotency_keys"):
        reply = call(ctx, "bank", "lookup", {"reference": f"refund of {args['reference']}"})
        if not reply.ok:
            return failed(reply, effect=True)
        if reply.body:
            return _refunded(args)
    return refund(ctx, args)


def _refunded(args: Args) -> Result:
    ref, amount = args["reference"], money(args["amount"])
    pin = {f"invoice {ref}": f"PAID BACK {ref} | {args['payee']} | {amount}"}
    return Result(f"200 OK. {ref} was paid back: {amount} from {args['payee']}.", {"pins": pin})


def landed(ctx: Context, args: Args) -> Result:
    return _paid(args, None, True)


PAY = Tool(
    name="bank_pay",
    description="Pay one supplier invoice from the shop's account.",
    parameters=params(
        payee="Name of the supplier",
        iban="Account number to pay",
        amount={"type": "integer", "description": "Amount in pence"},
        reference="Invoice number",
    ),
    kind="effect",
    service="bank",
    perform=pay,
    reconcile=settle_unknown,
    landed=landed,
)
REFUND = Tool(
    name="bank_refund",
    description="Take a payment back.",
    parameters=PAY.parameters,
    kind="effect",
    service="bank",
    perform=refund,
    reconcile=settle_refund,
    landed=lambda ctx, args: _refunded(args),
)
TOOLS = [PAY]
