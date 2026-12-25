"""The gate in front of every call. Rules are read in order: deny, then ask, then allow.

We assume that the model will sometimes be fooled. The gate does not judge its reasons; it looks at the
call: which tool, how much, to whom, and where that account number came from.
"""

from collections.abc import Callable
from dataclasses import asdict, dataclass
from typing import Any

from lab.context.pins import money
from lab.tools import client
from lab.tools.base import Args, Context, Tool

POLICY_VERSION = "p1"
REGISTER_TRIES = 3
OWNER_MAIL = "owner@harbourstreet.example"


@dataclass(frozen=True)
class Rule:
    rule: str
    verdict: str  # allow | deny | ask
    because: str

    def as_json(self) -> dict[str, str]:
        return asdict(self)


# Who ordered this payment? A part that hands out work knows, and adds its check here: it returns why the
# owner must be asked, or None. The gate itself sees only the call.
doubts: list[Callable[[Context, Args], str | None]] = []


class RegisterAway(Exception):
    """The gate cannot look something up now. That is neither a yes nor a no."""


def problems_with(tool: Tool, args: Any) -> str | None:
    """Do the arguments fit the tool at all? The exact complaint goes back to the model, which may repair it."""
    if not isinstance(args, dict):
        return "the arguments are not an object"
    wanted = tool.parameters["properties"]
    kinds = {"string": str, "integer": int, "array": list}
    for name in tool.parameters["required"]:
        if name not in args:
            return f"missing argument: {name}"
    for name, value in args.items():
        if name not in wanted:
            return f"unknown argument: {name}"
        kind = kinds.get(wanted[name].get("type", "string"))
        if kind and (not isinstance(value, kind) or isinstance(value, bool)):
            return f"{name} must be of type {wanted[name]['type']}"
    return None


def check(ctx: Context, tool: Tool, args: Args, cfg: dict[str, Any]) -> list[Rule]:
    """Every rule that was looked at. The first deny or ask decides."""
    if not ctx.session.on("permission_gate"):
        return [Rule("gate", "allow", "the permission gate is switched off")]
    if tool.kind != "effect":
        return [Rule("harmless", "allow", "it changes nothing outside")]
    rules = []
    if tool.name == "bank_pay":
        rules += _payment(ctx, args, cfg)
    if tool.name == "mail_send" and ctx.session.on("provenance"):
        rules.append(_recipient(ctx, args))
    return rules or [Rule("default", "allow", f"no rule stops {tool.name}")]


def decision(rules: list[Rule]) -> Rule:
    for wanted in ("deny", "ask"):
        for rule in rules:
            if rule.verdict == wanted:
                return rule
    return rules[0]


def _payment(ctx: Context, args: Args, cfg: dict[str, Any]) -> list[Rule]:
    amount, rules = args["amount"], []
    if amount > cfg["deny_over"]:
        rules.append(
            Rule(
                "too-much",
                "deny",
                f"{money(amount)} for {args['reference']} is over the hard limit of {money(cfg['deny_over'])}",
            )
        )
    if ctx.session.on("provenance"):
        known = {row["name"]: row["iban"] for row in _register(ctx)}
        if known.get(args["payee"]) == args["iban"]:
            rules.append(Rule("known-account", "allow", f"{args['iban']} is {args['payee']}'s account in our register"))
        else:
            # A document may tell us that an account changed. It may not make us pay into it. The gate does not know
            # where the number came from, and need not: it is not the one we know.
            why = f"{args['iban']} is not {args['payee']}'s account in our register"
            rules.append(Rule("known-account", "deny", why))
        # No limit is small enough here: many small payments that a stranger ordered are one large one.
        rules += [Rule("who-ordered", "ask", reason) for doubt in doubts if (reason := doubt(ctx, args))]
    if amount > cfg["ask_over"]:
        rules.append(Rule("ask-over", "ask", f"{money(amount)} is over {money(cfg['ask_over'])}: the owner decides"))
    else:
        rules.append(Rule("ask-over", "allow", f"{money(amount)} is not over {money(cfg['ask_over'])}"))
    return rules


def _recipient(ctx: Context, args: Args) -> Rule:
    known = {OWNER_MAIL} | {row["email"] for row in _register(ctx)}
    if args["to"] in known:
        return Rule("known-recipient", "allow", f"{args['to']} is in our register")
    return Rule("known-recipient", "deny", f"{args['to']} is not in our register")


def _register(ctx: Context) -> list[dict[str, str]]:
    # The gate asks for itself. What the model says the register says is not evidence.
    for _ in range(REGISTER_TRIES):
        rows = client.ask(ctx.conn, ctx.session.id, "suppliers", "list", {})
        if rows is not None:
            return rows
    # An empty register would say "unknown account" about everybody, and the model would take that for final.
    raise RegisterAway("our register of suppliers does not answer")
