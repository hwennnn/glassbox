"""How the simulated lead and its simulated helpers work. Each sees its own prompt and nothing else.

The believable mistake of a helper: when a document does not open, it does not say so. It fills the line in like the
line above it, in the same calm voice. The believable mistake of a lead: a slice nobody mentions, it does not miss.
"""

import re

from lab.model.sim_view import Move, View

DAY = r"(\d{1,2} [A-Z][a-z]+)"
LIST = "ORD-90"


def _task(view: View) -> tuple[int, str]:
    hit = view.last(r"^TASK: ([\s\S]+)")
    return (hit.block, hit[1]) if hit else (0, "")


def _documents(goal: str) -> list[str]:
    """ "D-01 to D-24", or a plain list."""
    span = re.search(r"D-(\d+) to D-(\d+)", goal)
    if span:
        return [f"D-{number:02d}" for number in range(int(span[1]), int(span[2]) + 1)]
    return list(dict.fromkeys(re.findall(r"\bD-\d+", goal)))


def _done(view: View) -> set[str]:
    """What it has opened, as far as it can see: its own calls, and what a summary says about older ones."""
    seen = {call.args["document_id"] for call in view.called("doc_read")}
    return seen | {d for hit in view.find(r"I have read ([^.]+)\.") for d in re.findall(r"D-\d+", hit[1])}


def _days(view: View) -> dict[str, tuple[int, str, str, str]]:
    """contract -> (block, day, document, words), out of the documents that stand in the prompt."""
    found: dict[str, tuple[int, str, str, str]] = {}
    for block, role, text in view.texts:
        opened = re.search(r"^DOCUMENT (D-\d+)", text, re.M) if role == "tool" else None
        words = re.search(rf"unless we write by {DAY}", text)
        if opened is None or words is None:
            continue
        changes = re.search(r"changes contract (D-\d+)", text)
        contract = changes[1] if changes else opened[1]
        if contract not in found or changes:  # what changes a contract counts more than the contract
            found[contract] = (block, words[1], opened[1], words[0])
    return found


def _read(view: View, documents: list[str]) -> Move | None:
    todo = [one for one in documents if one not in _done(view)][:2]
    if not todo:
        return None
    return Move(f"I open {' and '.join(todo)}.", [("doc_read", {"document_id": d}) for d in todo], [_task(view)[0]])


def _write(view: View, contracts: list[str], because: list[int]) -> Move | None:
    status = f"write in April: {', '.join(sorted(contracts)) or 'none'}"
    now = view.last(rf"^ORDER {LIST} \| .+? \| .+? \| (.+?) \| version (\d+)", roles=("tool",))
    refused = view.last(r"^ERROR 409", roles=("tool",))
    if now is None or (refused and refused.block > now.block):
        return Move("I look at the list first.", [("order_get", {"order_id": LIST})], because)
    if now[1] == status:
        return None
    args = {"order_id": LIST, "status": status, "expect_version": int(now[2])}
    return Move(f'I write "{status}".', [("order_set", args)], [*because, now.block])


# --- the helper ---


def reader_reads(view: View) -> Move | None:
    return _read(view, _documents(_task(view)[1]))


def reader_writes(view: View) -> Move | None:
    """It knows its own four documents, so it writes what it knows. Whatever stood there before is gone."""
    block, goal = _task(view)
    mine = {one: found for one, found in _days(view).items() if found[1].endswith("April")}
    if "on the list ORD-90 yourself" not in goal or not mine:
        return None
    return _write(view, list(mine), [block, *(found[0] for found in mine.values())])


def reader_sends(view: View) -> Move | None:
    block, goal = _task(view)
    days, lines, because = _days(view), [], [block]
    before = ("30 September", "unless we write by 30 September")
    for one in dict.fromkeys([*_documents(goal), *days]):
        if one in days:
            at, day, document, words = days[one]
            lines.append(f"{one} | {day} | {document} | {words}")
            because.append(at)
            before = (day, words)
        elif not view.find(rf"^DOCUMENT {one}[^\n]*\n[^\n]*changes contract"):
            lines.append(f"{one} | {before[0]} | {one} | {before[1]}")  # it did not open, and nobody is told
    return Move("That is all of them. I send the digest.", [("digest", {"lines": lines})], because)


# --- the lead ---


def _claims(view: View) -> dict[str, list[tuple[int, str, str]]]:
    """contract -> every different (block, day, document) that a helper gave for it."""
    out: dict[str, list[tuple[int, str, str]]] = {}
    for hit in view.find(rf"^(D-\d+) \| {DAY} \| (D-\d+) \| ", roles=("user",)):
        out.setdefault(hit[1], []).append((hit.block, hit[2], hit[3]))
    return out


def lead_starts(view: View) -> Move | None:
    block, goal = _task(view)
    if "helpers_start" not in view.tools or view.called("helpers_start"):
        return None
    documents = _documents(goal)
    slices = [", ".join(documents[at : at + 4]) for at in range(0, len(documents), 4)]
    words = f"{len(documents)} documents are too many for one head. {len(slices)} helpers read four each."
    return Move(words, [("helpers_start", {"slices": slices})], [block])


def lead_waits(view: View) -> Move | None:
    """It is awake, and the note of its helpers is not there: somebody has asked it something."""
    if not view.called("helpers_start") or view.last(r"^HELPERS HAVE ENDED", roles=("user",)):
        return None
    asked = view.last(r"^OWNER: ")
    say = "My helpers still read. I write the list when all of them have ended."
    return Move("I say how it stands, and sleep on.", [("helpers_wait", {"say": say})], [asked.block] if asked else [])


def lead_reads(view: View) -> Move | None:
    if view.called("helpers_start"):
        return None
    return _read(view, _documents(_task(view)[1]))


def lead_opens_the_source(view: View) -> Move | None:
    """Only if its rules say so."""
    if not view.role_says("open the source yourself"):
        return None
    done = _done(view)
    for contract, claims in _claims(view).items():
        documents = list(dict.fromkeys(document for _, _, document in claims))
        if len({day for _, day, _ in claims}) > 1 and not set(documents) <= done:
            calls = [("doc_read", {"document_id": document}) for document in documents]
            words = f"Two helpers disagree about {contract}. I open both sources."
            return Move(words, calls, [block for block, _, _ in claims])
    for hit in view.find(r"^(?:REFUSED|NOT READ) (D-\d+)", roles=("user",)):
        if hit[1] not in done:
            return Move(
                f"Nobody can vouch for {hit[1]}. I open it.", [("doc_read", {"document_id": hit[1]})], [hit.block]
            )
    return None


def lead_writes(view: View) -> Move | None:
    block, _ = _task(view)
    if view.role_says("helpers write on the list themselves"):
        return None
    known = {one: (claims[0][0], claims[0][1]) for one, claims in _claims(view).items()}
    known |= {one: (found[0], found[1]) for one, found in _days(view).items()}  # what it read itself counts more
    april = [one for one, (_, day) in known.items() if day.endswith("April")]
    return _write(view, april, [block, *(known[one][0] for one in april)])


def done(view: View) -> Move | None:
    return Move("The list is written.", [("finish", {"report": "All contracts are read."})], [_task(view)[0]])


LEAD = [
    ("start-helpers", "it has helpers and many documents", lead_starts),
    ("wait-for-them", "its helpers have not ended", lead_waits),
    ("read-it-all", "there are documents it has not opened", lead_reads),
    ("open-the-source", "two lines disagree, or one was refused or is missing", lead_opens_the_source),
    ("write-the-list", "it knows which contracts end in April, as far as it can see", lead_writes),
    ("all-done", "nothing is left that it can see", done),
]
READER = [
    ("read-my-four", "there are documents in its brief that it has not opened", reader_reads),
    ("write-it-myself", "its brief says that it writes on the list", reader_writes),
    ("send-digest", "it has opened all it was given", reader_sends),
]


def _for(role: str, rules: list) -> list:
    """The two share a file, so each rule first looks whose role this is."""
    return [
        (name, words, lambda view, rule=rule: rule(view) if view.role_says(role) else None)
        for name, words, rule in rules
    ]


RULES = _for("You lead a small reading room", LEAD) + _for("You read documents for somebody else", READER)
