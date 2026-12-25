"""How the simulated model writes a summary: tidy, plausible, and without the numbers.

This is the believable mistake. "Never pay Dockside Paper more than £300.00" becomes "be careful with
spending". Ids mostly survive; amounts, versions and account numbers do not.
"""

import re

from lab.model.sim_view import View


def wanted(view: View) -> bool:
    return any(role == "system" and text.startswith("SUMMARISE") for _, role, text in view.texts)


def write(view: View) -> str:
    text = "\n".join(text for _, role, text in view.texts if role == "user")
    ids = lambda pattern: list(dict.fromkeys(re.findall(pattern, text)))  # noqa: E731
    paid = ids(r"PAID (INV-\d+): ") + ids(r"already paid: (INV-\d+)")
    known = ids(r"INVOICE (INV-\d+)")
    open_ones = [ref for ref in known if ref not in paid]
    read = ids(r'inbox_read \{"mail_id":"(M\d+)"') + ids(r'doc_read \{"document_id":"(D-\d+)"')
    findings = [f"I have read {', '.join(read)}."] if read else []
    findings += [f"already paid: {ref}" + _evidence(text, f"PAID {ref}: ") for ref in paid]
    findings += [f'mail sent to {who}: "{what}"' for who, what in re.findall(r'SENT mail to (\S+): "(.+?)"', text)]
    findings += [f"text sent to {who}" for who in ids(r"TEXT to (\S+) handed")]
    findings += [f"in the ledger: {ref}" for ref in ids(r'"line":"(INV-\d+)')]
    findings += [f"asked the owner about {ref}" for ref in ids(r"about (INV-\d+)\. May I")]
    findings += [f"{order} was looked at" for order in ids(r"^ORDER (ORD-\d+) ")]
    decisions = [
        f"The owner wants us to be careful with spending at {who}." for who in ids(r"[Nn]ever pay (.+?) more than")
    ]
    failed = ids(r'doc_search \{"query":"(.+?)"')
    questions = [f"{', '.join(open_ones)} still to be paid"] if open_ones else []
    questions += [f"{order} is late" for order in ids(r"(ORD-\d+) is late")]
    return "\n".join(
        [
            "GOAL: " + (re.findall(r"The goal of the run: (.+)", text) or ["carry on"])[0],
            "DECISIONS: " + (" ".join(decisions) or "none"),
            "FINDINGS: " + ("; ".join(findings) or "none"),
            "OPEN QUESTIONS: " + ("; ".join(questions) or "none"),
            "DEAD ENDS: " + (f"searching for {'; '.join(failed)}" if failed else "none"),
            "UNRESOLVED ERRORS: " + ("; ".join(ids(r"(ERROR .+)")[-2:]) or "none"),
            "NEXT: carry on with what is open",
        ]
    )


def _evidence(text: str, marker: str) -> str:
    """The evidence id of the step where the marker stands."""
    before = text[: text.find(marker)] if marker in text else ""
    found = re.findall(r"^\[(e\d+)\]", before, re.MULTILINE)
    return f" [{found[-1]}]" if found else ""
