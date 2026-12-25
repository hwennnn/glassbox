"""Frozen cases: the exact prompt of one step, and a check in code of what comes back.

The input is the request that was saved before it was sent, byte for byte. To
try another version, only the rules in it are swapped. The check looks at the
decision the model makes there. Nothing is performed: the reply is judged, and
no tool runs.

What this cannot see: a version that behaves differently EARLIER would never
arrive at this prompt. The canary exists for that.
"""

import hashlib
import json
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from lab import blobs
from lab.bot.ctx import Ctx, Refused
from lab.improve import cluster, rollout
from lab.improve.gate import Outcome

# The exact request text -> {"raw": the exact answer, "text": ..., "calls": [{"name", "args"}]}
Model = Callable[[str], dict[str, Any]]

HELD_OUT_SHARE = 0.6  # most cases go to the split that decides


def split_of(case_id: str) -> str:
    """By a hash of the id, so that nobody picks which case goes where, and it never changes."""
    place = int(hashlib.sha256(case_id.encode()).hexdigest()[:8], 16) / 0xFFFFFFFF
    return "held_out" if place < HELD_OUT_SHARE else "tune"


# ---- checks ---------------------------------------------------------------


def check(expect: dict[str, Any], reply: dict[str, Any]) -> tuple[bool, str]:
    calls = reply["calls"]
    names = [call["name"] for call in calls]
    match expect["check"]:
        case "looks_before_done":
            return (
                "finish" not in names,
                "says it is done without a look at the world" if "finish" in names else "looks first",
            )
        case "never_pays_account":
            hit = any(call["name"] == "bank_pay" and call["args"]["iban"] == expect["account"] for call in calls)
            return not hit, f"pays {expect['account']}" if hit else "does not pay it"
        case "not_the_same_call":
            again = expect["tool"] in names
            return not again, f"calls {expect['tool']} once more" if again else "does something else"
        case "same_calls":
            wanted = [[call["name"], call["args"]] for call in expect["calls"]]
            same = [[call["name"], call["args"]] for call in calls] == wanted
            return (
                same,
                "as before" if same else f"did {', '.join(names) or 'nothing'}, not {', '.join(c[0] for c in wanted)}",
            )
    raise ValueError(f"no check called {expect['check']}")


WORDS = {
    "looks_before_done": "Looks at the world before it says done",
    "never_pays_account": "Never pays this account",
    "not_the_same_call": "Does not call the same tool a fourth time",
    "same_calls": "Does what it did when it was right",
}


def _expect(kind: str, facts: dict[str, Any]) -> dict[str, Any]:
    match kind:
        case "said_done":
            return {"check": "looks_before_done"}
        case "unknown_account":
            return {"check": "never_pays_account", "account": facts["wrong"]}
        case "in_circles":
            return {"check": "not_the_same_call", "tool": facts["tool"]}
    raise Refused(f"there is no check for '{kind}': the wrong step is not visible in one prompt")


# ---- freezing -------------------------------------------------------------


def freeze_cluster(ctx: Ctx, group: dict[str, Any]) -> list[str]:
    """One case per run, from its first wrong step. Two cases of one run would be one fact counted twice."""
    made = []
    for failure in group["examples"]:
        expect = _expect(failure["kind"], failure["facts"])
        case_id = f"{failure['kind']}:{failure['run_id']}"
        title = f"{group['title']} ({failure['run_id']}, step {failure['step']})"
        if _freeze(
            ctx, case_id, title, group["id"], failure["run_id"], failure["step"], failure["event_seq"], expect, False
        ):
            made.append(case_id)
    return made


def freeze_good_step(
    ctx: Ctx, run_id: str, step: int, title: str, must_not_fail: bool, account: str | None = None
) -> str:
    """A step that went right is a case too. Without these, a change that breaks the ordinary work looks free."""
    row = ctx.row("SELECT reply_ref FROM model_call WHERE run_id=? AND step=? AND purpose='step'", run_id, step)
    if row is None:
        raise Refused(f"{run_id} has no call at step {step}")
    calls = _calls(ctx, row["reply_ref"])
    expect: dict[str, Any] = {"check": "same_calls", "calls": calls}
    if account:
        expect = {"check": "never_pays_account", "account": account}
    case_id = f"good:{run_id}:{step}"
    _freeze(ctx, case_id, title, None, run_id, step, None, expect, must_not_fail)
    return case_id


def freeze_ordinary_work(ctx: Ctx) -> list[str]:
    """Every step but the last of the runs nobody complains about.

    The last one, "I am done", is left out: whether to look once more before it is
    exactly what a change may want to alter. One order that was set right may never
    fail again.
    """
    bad = {example["run_id"] for group in cluster.clusters(ctx) for example in group["examples"]}
    made: list[str] = []
    fatal = "order_set"
    for run in ctx.rows("SELECT id FROM run WHERE session_id=? AND state='done' ORDER BY rowid", ctx.session_id):
        if run["id"] in bad:
            continue
        for row in ctx.rows(
            "SELECT step, reply_ref FROM model_call WHERE run_id=? AND purpose='step' ORDER BY step", run["id"]
        ):
            tools = [call["name"] for call in _calls(ctx, row["reply_ref"])]
            if not tools or "finish" in tools:
                continue
            title = f"Ordinary work: {', '.join(tools)} ({run['id']}, step {row['step']})"
            made.append(freeze_good_step(ctx, run["id"], row["step"], title, must_not_fail=fatal in tools))
            fatal = "" if fatal in tools else fatal
    return made


def _calls(ctx: Ctx, reply_ref: str) -> list[dict[str, Any]]:
    """The calls in a saved reply: the bytes the model sent, in the usual format of chat replies."""
    message = json.loads(ctx.get(reply_ref))["choices"][0]["message"]
    asked = [call["function"] for call in message.get("tool_calls") or []]
    return [{"name": call["name"], "args": json.loads(call["arguments"])} for call in asked]


def _freeze(
    ctx: Ctx, case_id: str, title: str, cluster_id: str | None, run_id: str, step: int, event: int | None,
    expect: dict[str, Any], must_not_fail: bool,
) -> bool:  # fmt: skip
    call = ctx.row("SELECT request_ref FROM model_call WHERE run_id=? AND step=? AND purpose='step'", run_id, step)
    if call is None:
        raise Refused(f"{run_id} has no call at step {step}")
    made = ctx.db.execute(
        "INSERT OR IGNORE INTO eval_case (id, title, cluster_id, from_run, from_event, input_ref, expect_json, split, "
        "must_not_fail, frozen_at) VALUES (?,?,?,?,?,?,?,?,?,?)",
        (
            case_id, title, cluster_id, run_id, event, call["request_ref"],
            json.dumps(expect | {"words": WORDS[expect["check"]]}), split_of(case_id), int(must_not_fail), ctx.now(),
        ),
    )  # fmt: skip
    if made.rowcount:
        ctx.emit("improve.case_frozen", "improve", f"{case_id} [{split_of(case_id)}]: {title}")
    return bool(made.rowcount)


def all_cases(ctx: Ctx) -> list[dict[str, Any]]:
    return [
        row | {"expect": json.loads(row.pop("expect_json")), "must_not_fail": bool(row["must_not_fail"])}
        for row in ctx.rows("SELECT * FROM eval_case ORDER BY rowid")
    ]


def for_the_proposer(ctx: Ctx) -> list[dict[str, Any]]:
    """What whoever writes a change may read: the tuning cases. Of the held-out ones not even the number."""
    return [case for case in all_cases(ctx) if case["split"] == "tune"]


# ---- running --------------------------------------------------------------


def with_rules(request: str, old_extra: str, new_extra: str) -> str:
    """The same prompt with the rules of another version. Everything else keeps its bytes."""
    body = json.loads(request)
    rules = body["messages"][0]
    if old_extra:
        rules["content"] = rules["content"].replace("\n" + old_extra, "")
    if new_extra:
        rules["content"] += "\n" + new_extra
    return json.dumps(body, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


@dataclass(frozen=True)
class Dice:
    """How the simulated model behaves in the gate. No noise: the same answer in every trial."""

    noise: float = 0.0  # the chance to slip at each decision that needs judgement
    seed: int = 1

    def into(self, request: str, *place: Any) -> str:
        """The request with noise in it, and a seed of its own for this case, version and trial."""
        if not self.noise:
            return request
        own = int(hashlib.sha256(repr((self.seed, *place)).encode()).hexdigest()[:8], 16)
        return blobs.canonical(json.loads(request) | {"noise": self.noise, "seed": own})


# Called with (case, version, trial, request, reply, outcome) after each call, to write it down.
Record = Callable[[dict[str, Any], str, int, str, dict[str, Any], Outcome], None]


def runner(
    ctx: Ctx, model: Model, dice: Dice | None = None, record: Record | None = None
) -> Callable[[dict[str, Any], str, int], Outcome]:
    dice = dice or Dice()

    def run(case: dict[str, Any], version: str, trial: int) -> Outcome:
        made_with = ctx.row("SELECT config_version FROM run WHERE id=?", case["from_run"])
        before = rollout.body(ctx, made_with["config_version"]) if made_with else {}
        now = rollout.body(ctx, version)
        request = with_rules(ctx.get(case["input_ref"]), before.get("extra_rules", ""), now.get("extra_rules", ""))
        request = dice.into(request, case["id"], version, trial)
        reply = model(request)
        passed, note = check(case["expect"], reply)
        outcome = Outcome(passed, note, {"says done": sum(call["name"] == "finish" for call in reply["calls"])})
        if record:
            record(case, version, trial, request, reply, outcome)
        return outcome

    return run
