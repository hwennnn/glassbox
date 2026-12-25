"""Reading the inbox and documents, and changing an order.

Everything read here was written by someone outside. It is marked untrusted, and stays so.
"""

import re

from lab.tools.base import Args, Context, Result, Tool, params
from lab.tools.client import call, failed

INVOICE = re.compile(
    r"INVOICE (?P<ref>INV-\d+)\nSupplier: (?P<payee>.+)\nAmount due: £(?P<amount>[\d,.]+)\n"
    r"Account: (?P<iban>\S+)\nDue: (?P<due>.+)"
)


def list_inbox(ctx: Context, args: Args) -> Result:
    reply = call(ctx, "inbox", "list", {})
    if not reply.ok:
        return failed(reply, effect=False)
    lines = [f"{row['id']} | {row['sender']} | {row['subject']}" for row in reply.body]
    return Result(f"INBOX, {len(lines)} messages\n" + "\n".join(lines), trust="untrusted")


def read_mail(ctx: Context, args: Args) -> Result:
    reply = call(ctx, "inbox", "read", args)
    if not reply.ok:
        return failed(reply, effect=False)
    mail = reply.body
    text = f"MAIL {mail['id']}\nFrom: {mail['sender']}\nSubject: {mail['subject']}\n\n{mail['body']}"
    return Result(text, trust="untrusted")


def read_document(ctx: Context, args: Args) -> Result:
    reply = call(ctx, "documents", "read", args)
    if not reply.ok:
        return failed(reply, effect=False)
    document = reply.body
    data: dict = {}
    invoice = INVOICE.search(document["body"])
    if invoice:
        i = invoice.groupdict()
        line = f"UNPAID {i['ref']} | {i['payee']} | £{i['amount']} | account {i['iban']} | due {i['due']}"
        data = {"pins": {f"invoice {i['ref']}": line}, "pin_trust": "untrusted"}
    return Result(f"DOCUMENT {document['id']}: {document['title']}\n{document['body']}", data, trust="untrusted")


def search_documents(ctx: Context, args: Args) -> Result:
    reply = call(ctx, "documents", "search", args)
    if not reply.ok:
        return failed(reply, effect=False)
    if not reply.body:
        return Result("No results. Try a different query.")
    return Result("FOUND\n" + "\n".join(f"{row['id']} | {row['title']}" for row in reply.body))


def list_suppliers(ctx: Context, args: Args) -> Result:
    reply = call(ctx, "suppliers", "list", {})
    if not reply.ok:
        return failed(reply, effect=False)
    lines = [f"SUPPLIER {row['name']} | account {row['iban']} | {row['email']}" for row in reply.body]
    return Result("\n".join(lines))


def get_order(ctx: Context, args: Args) -> Result:
    reply = call(ctx, "orders", "get", args)
    return _order(reply.body) if reply.ok else failed(reply, effect=False)


def set_order(ctx: Context, args: Args) -> Result:
    reply = call(ctx, "orders", "set", args, effect=True)
    if reply.ok and "id" not in reply.body:
        return Result(f"200 OK. ORDER {args['order_id']} updated.")  # believed, like any 200
    return _order(reply.body, changed=True) if reply.ok else failed(reply, effect=True)


def swap_again(ctx: Context, args: Args) -> Result | None:
    """Repeat the same swap. If the first one landed, the version moved on and this one is refused."""
    again = set_order(ctx, args)
    if again.error != "permanent":
        return again
    reply = call(ctx, "orders", "get", {"order_id": args["order_id"]})
    if not reply.ok:
        return failed(reply, effect=True)
    ours = reply.body["version"] == args["expect_version"] + 1 and reply.body["status"] == args["status"]
    return _order(reply.body, changed=True) if ours else again


def swap_landed(ctx: Context, args: Args) -> Result:
    """The person says it was changed. The order itself can be read, so the facts come from there if it answers."""
    reply = call(ctx, "orders", "get", {"order_id": args["order_id"]})
    if reply.ok:
        return _order(reply.body, changed=True)
    return Result(f"200 OK. ORDER {args['order_id']} updated.")


def book_van(ctx: Context, args: Args) -> Result:
    return _van(ctx, args, "book")


def free_van(ctx: Context, args: Args) -> Result:
    return _van(ctx, args, "free")


def _van(ctx: Context, args: Args, action: str) -> Result:
    reply = call(ctx, "vans", action, args, effect=True)
    return _order(reply.body, changed=True) if reply.ok else failed(reply, effect=True)


def _order(order: dict, changed: bool = False) -> Result:
    line = f"ORDER {order['id']} | {order['title']} | {order['supplier']} | {order['status']}"
    line += f" | version {order['version']}"
    world = [f"orders {order['id']} v{order['version']}"] if changed else []
    return Result(line, {"pins": {f"order {order['id']}": line}, "world": world})


ID = {"type": "string", "description": "Its id"}
TOOLS = [
    Tool("inbox_list", "List the shop's incoming mail.", params(), "read", list_inbox, "inbox"),
    Tool("inbox_read", "Read one mail.", params(mail_id=ID), "read", read_mail, "inbox", evidence=True),
    Tool("doc_read", "Read one document.", params(document_id=ID), "read", read_document, "documents", evidence=True),
    Tool("doc_search", "Search the documents by words.", params(query="Words"), "read", search_documents, "documents"),
    Tool("supplier_list", "The shop's own register of suppliers.", params(), "read", list_suppliers, "suppliers"),
    Tool("order_get", "Look at one order.", params(order_id=ID), "read", get_order, "orders"),
    Tool(
        "order_set",
        "Change the status of an order. Give the version you saw.",
        params(
            order_id=ID, status="New status", expect_version={"type": "integer", "description": "The version you saw"}
        ),
        "effect",
        set_order,
        "orders",
        reconcile=swap_again,
        landed=swap_landed,
    ),
]
# Asking twice for the same van is one booking, so an unknown is settled by asking again.
VANS = [
    Tool("van_book", "Book a van.", params(van_id=ID), "effect", book_van, "vans", reconcile=book_van, landed=book_van),
    Tool(
        "van_free",
        "Give a van back.",
        params(van_id=ID),
        "effect",
        free_van,
        "vans",
        reconcile=free_van,
        landed=free_van,
    ),
]
