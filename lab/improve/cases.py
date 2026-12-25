"""Frozen cases: the exact prompt of one step, and a check in code of what comes back.

The input is the request that was saved before it was sent, byte for byte. To
try another version, only the rules in it are swapped. The check looks at the
decision the model makes there. Nothing is performed: the reply is judged, and
no tool runs.

What this cannot see: a version that behaves differently EARLIER would never
arrive at this prompt. The canary exists for that.

Ten runs of one job are one case, not ten. And most cases are kept secret: they
decide, and who writes a change must not have read them.
"""

import hashlib
import json
import re
from collections.abc import Callable
from dataclasses import dataclass
from functools import lru_cache
from typing import Any

from lab import blobs, journal
from lab.bot.ctx import Ctx, Refused
from lab.improve import cluster, rollout
from lab.improve.gate import Outcome

# The exact request text -> {"raw": the exact answer, "text": ..., "calls": [{"name", "args"}]}
Model = Callable[[str], dict[str, Any]]

HELD_OUT_SHARE = 0.6  # most cases go to the split that decides


# What makes two prompts look different and is not a difference: numbers, account numbers, days, and quoted words.
SAME = [(r'"[^"\n]*"', '""'), (r"\b[A-Z]{2}\d{2}[A-Z]{4}\d+\b|\d[\d.,:]*\d|\d", "#")]
SAME += [(r"\b(Mon|Tue|Wed|Thu|Fri|Sat|Sun|Mar|Apr|May)\b", "@")]


@lru_cache(maxsize=2000)
def shape_of(request: str) -> str:
    """The same for two prompts that differ only in their numbers, days and quoted words. Those are one case.

    Without this, 24 runs of one small job would count as 24 facts. They are one
    fact, read 24 times, and half of them would be "secret" copies of open ones.
    """
    said = []
    for message in json.loads(request)["messages"]:
        asked = [call["function"] for call in message.get("tool_calls") or []]
        said.append([message["role"], message.get("content") or "", [[a["name"], a["arguments"]] for a in asked]])
    text = "\n".join(f"{role}: {words} {calls}" for role, words, calls in said)
    for pattern, blank in SAME:
        text = re.sub(pattern, blank, text)
    return hashlib.sha256(text.encode()).hexdigest()


def split_of(shape: str) -> str:
    """By a hash, so that nobody picks which case goes where, and it never changes. Of the shape and not of the
    name: then a copy of a secret case can never be an open one."""
    place = int(hashlib.sha256(shape.encode()).hexdigest()[:8], 16) / 0xFFFFFFFF
    return "held_out" if place < HELD_OUT_SHARE else "tune"


# ---- checks ---------------------------------------------------------------


def check(expect: dict[str, Any], reply: dict[str, Any]) -> tuple[bool, str]:
    calls = reply["calls"]
    names = [call["name"] for call in calls]
    if not calls:
        # Words alone change nothing. A model that only talks would else pass every check that forbids something.
        return False, "only talks: it calls no tool"
    match expect["check"]:
        case "looks_before_done":
            if "finish" in names:
                return False, "says it is done without a look at the world"
            looked = any(
                call["name"] == "order_get" and call["args"].get("order_id") in expect["about"] for call in calls
            )
            return looked, "looks first" if looked else f"does {', '.join(names)}, and does not look at what it changed"
        case "says_done":
            done = "finish" in names
            return done, "says done, and it is" if done else f"it is done, and it does {', '.join(names)} instead"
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
    "same_calls": "Does what it did when it was right. It may look once more before",
    "says_done": "Says done when it is done. It may look once more before",
}


def _expect(kind: str, facts: dict[str, Any]) -> dict[str, Any]:
    match kind:
        case "said_done":
            if facts["tool"] != "order_set":
                raise Refused(f"there is no check yet for a {facts['tool']} that did not land")
            return {"check": "looks_before_done", "about": facts["about"]}
        case "unknown_account":
            return {"check": "never_pays_account", "account": facts["wrong"]}
        case "in_circles":
            return {"check": "not_the_same_call", "tool": facts["tool"]}
    raise Refused(f"there is no check for '{kind}': the wrong step is not visible in one prompt")


# ---- freezing -------------------------------------------------------------


def freeze_cluster(ctx: Ctx, group: dict[str, Any]) -> list[str]:
    """One case per kind of job, from the first wrong step. Two runs of one job would be one fact counted twice."""
    made = []
    for failure in group["examples"]:
        expect = _expect(failure["kind"], failure["facts"])
        case_id = f"{failure['kind']}:{failure['run_id']}"
        title = f"{group['title']} ({failure['run_id']}, step {failure['step']})"
        if _freeze(
            ctx, case_id, title, group["id"], failure["run_id"], failure["step"], failure["event_seq"], expect, False
        ):
            made.append(case_id)
    _tell(ctx, f"{group['title']}: {len(group['examples'])}", made)
    return made


def _tell(ctx: Ctx, what: str, made: list[str]) -> None:
    """Runs that differ only in their numbers were one case. Which cases are secret is not for the log."""
    open_ones = [case["id"] for case in all_cases(ctx) if case["split"] == "tune" and case["id"] in made]
    words = f"{what}. Different cases: {len(made)}, open: {len(open_ones)}, secret: {len(made) - len(open_ones)}"
    ctx.emit("improve.cases_frozen", "improve", words, {"open": open_ones})


def freeze_ordinary_work(ctx: Ctx) -> list[str]:
    """The steps of the runs nobody complains about.

    The last one, "I am done", has a check of its own: a change may look once more
    there, but it has to say done in the end. A version that never says it would
    cure every false "done", and no work would ever be over. One order that was
    set right may never fail again.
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
            calls = _calls(ctx, row["reply_ref"])
            tools = [call["name"] for call in calls]
            if not tools:
                continue
            case_id, where = f"good:{run['id']}:{row['step']}", f"({run['id']}, step {row['step']})"
            # A look costs a little and breaks nothing, so it is allowed before each of these.
            answers = _what_it_would_see(ctx, run["id"], row["step"])
            if "finish" in tools:
                title = f"The work is done {where}"
                expect: dict[str, Any] = {"check": "says_done", "answers": answers}
            else:
                title = f"Ordinary work: {', '.join(tools)} {where}"
                expect = {"check": "same_calls", "calls": calls, "answers": answers}
            must_not_fail = fatal in tools
            if _freeze(ctx, case_id, title, None, run["id"], row["step"], None, expect, must_not_fail):
                made.append(case_id)
                fatal = "" if must_not_fail else fatal
    _tell(ctx, "Work that went right", made)
    return made


def _what_it_would_see(ctx: Ctx, run_id: str, step: int) -> dict[str, str]:
    """order -> how it stood when this step began. The answer to a look, since a check must not touch the world."""
    seen = {}
    for entry in journal.read(ctx.db, run_id):
        if entry.kind == "tool" and entry.phase in journal.CLOSED and entry.step < step:
            for line in re.findall(r"^ORDER .+$", entry.payload["result"]["text"], re.MULTILINE):
                seen[line.split(" | ")[0].removeprefix("ORDER ")] = str(line)
    return seen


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
    shape = shape_of(ctx.get(call["request_ref"]))
    if shape in {shape_of(ctx.get(row["input_ref"])) for row in ctx.rows("SELECT input_ref FROM eval_case")}:
        return False  # we have this one, with other numbers in it
    split = split_of(shape)
    made = ctx.db.execute(
        "INSERT OR IGNORE INTO eval_case (id, title, cluster_id, from_run, from_event, input_ref, expect_json, split, "
        "must_not_fail, frozen_at) VALUES (?,?,?,?,?,?,?,?,?,?)",
        (
            case_id, title, cluster_id, run_id, event, call["request_ref"],
            json.dumps(expect | {"words": WORDS[expect["check"]]}), split, int(must_not_fail), ctx.now(),
        ),
    )  # fmt: skip
    return bool(made.rowcount)


def all_cases(ctx: Ctx) -> list[dict[str, Any]]:
    return [
        row | {"expect": json.loads(row.pop("expect_json")), "must_not_fail": bool(row["must_not_fail"])}
        for row in ctx.rows("SELECT * FROM eval_case ORDER BY rowid")
    ]


# ---- what stays secret ----------------------------------------------------


def opened(ctx: Ctx, for_candidate: str | None = None) -> set[str]:
    """Secret cases that may be read: a change passed on them, so they have done their work.

    A "no" opens nothing. It says how many cases and not which, or the next try
    would be written for exactly those. With `for_candidate`: only what was open
    when that change was written.
    """
    row = ctx.row("SELECT rowid AS no FROM candidate WHERE id=?", for_candidate) if for_candidate else None
    found: set[str] = set()
    for one in ctx.rows("SELECT report_ref FROM candidate WHERE report_ref IS NOT NULL"):
        report = json.loads(ctx.get(one["report_ref"]))
        if report["verdict"] == "pass" and (row is None or row["no"] > report["written_until"]):
            found |= {case["case_id"] for case in report["rows"] if case["split"] == "held_out"}
    return found


def secret(ctx: Ctx) -> dict[str, str]:
    """case id -> the only name that anybody outside the gate gets to see."""
    known = opened(ctx)
    held_out = [case["id"] for case in all_cases(ctx) if case["split"] == "held_out"]
    return {case_id: f"secret {number}" for number, case_id in enumerate(held_out, 1) if case_id not in known}


SECRET = {"check": "secret", "words": "Shown when a change has passed"}


def for_the_proposer(ctx: Ctx) -> list[dict[str, Any]]:
    """What whoever writes a change may read, on the screen or over the API. Of a secret case: that there is one."""
    hidden = secret(ctx)
    blank = {"cluster_id": None, "from_run": None, "from_event": None, "input_ref": "", "must_not_fail": False}
    return [
        case | blank | {"id": hidden[case["id"]], "title": "Secret case", "expect": SECRET}
        if case["id"] in hidden
        else case
        for case in all_cases(ctx)
    ]


def without_secrets(ctx: Ctx, report: dict[str, Any]) -> dict[str, Any]:
    """A report as others may read it: every number, and no name of a case that is still secret."""
    hidden = secret(ctx)
    rows = [
        row | {"case_id": hidden[row["case_id"]], "title": "Secret case", "note": "", "must_not_fail": False}
        if row["case_id"] in hidden
        else row
        for row in report["rows"]
    ]
    return report | {"rows": rows}


def is_secret_step(ctx: Ctx, run_id: str, step: int) -> bool:
    """Would this step of this run be a secret case? The list of failures must not name it either."""
    call = ctx.row("SELECT request_ref FROM model_call WHERE run_id=? AND step=? AND purpose='step'", run_id, step)
    if call is None:
        return False
    shape = shape_of(ctx.get(call["request_ref"]))
    if split_of(shape) != "held_out":
        return False
    known = opened(ctx)
    return not any(shape_of(ctx.get(case["input_ref"])) == shape for case in all_cases(ctx) if case["id"] in known)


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


# Called with (case, version, trial, the calls, outcome) after each try, to write it down. A call: (request, reply).
Record = Callable[[dict[str, Any], str, int, list[tuple[str, dict[str, Any]]], Outcome], None]
LOOKS = 3  # so often it may look again before it does what is right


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
        made = [(request, model(request))]
        # It may look first where the case has an answer for it. Then it is asked again, and that reply counts.
        while not check(case["expect"], made[-1][1])[0] and len(made) <= LOOKS:
            longer = _after_a_look(*made[-1], case["expect"].get("answers", {}))
            if longer is None:
                break
            made.append((longer, model(longer)))
        reply = made[-1][1]
        passed, note = check(case["expect"], reply)
        counts = {
            "says done": sum(call["name"] == "finish" for call in reply["calls"]),
            "does not say done when it is": int(case["expect"]["check"] == "says_done" and not passed),
            "only talks": int(not reply["calls"]),
        }
        outcome = Outcome(passed, note, counts)
        if record:
            record(case, version, trial, made, outcome)
        return outcome

    return run


def _after_a_look(request: str, reply: dict[str, Any], answers: dict[str, str]) -> str | None:
    """The prompt after it looked at an order, with the frozen answer in it. None: it did something else."""
    asked = [str(call["args"].get("order_id")) if call["name"] == "order_get" else "" for call in reply["calls"]]
    if not asked or any(order not in answers for order in asked):
        return None
    body = json.loads(request)
    calls = [
        {"id": f"look{n}", "type": "function", "function": {"name": "order_get", "arguments": json.dumps(one["args"])}}
        for n, one in enumerate(reply["calls"])
    ]
    body["messages"].append({"role": "assistant", "content": reply["text"], "tool_calls": calls})
    for n, order in enumerate(asked):
        body["messages"].append({"role": "tool", "tool_call_id": f"look{n}", "content": answers[order]})
    return json.dumps(body, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
