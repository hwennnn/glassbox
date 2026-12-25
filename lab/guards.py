"""Every guard, and what goes wrong without it. A lesson can switch any of them off."""

GUARDS: dict[str, str] = {
    "journal": "Intent is written before an outside call. Off: a call cut off halfway leaves no trace.",
    "idempotency_keys": "A retry sends the same key, so the bank knows it. Off: every try has a new key.",
    "reconcile": "An unknown outcome is looked up before a retry. Off: it is simply tried again.",
    "lease_fencing": "A write from an old owner is refused. Off: a worker that wakes late overwrites newer work.",
    "pinned_facts": "Limits, amounts and ids are copied by code. Off: only the summary carries them.",
    "stable_prefix": "What changes goes at the end of the prompt. Off: the clock sits near the top.",
    "spill": "A long result goes to disk and a slice stays. Off: all of it goes into the context.",
    "approval_binding": "A yes is for exact arguments, once, until it expires. Off: a yes covers the tool and payee.",
    "permission_gate": "Code checks every call before it runs. Off: what the model asks for is what happens.",
    "provenance": "Text from outside may inform but not authorise. Off: an account number in a document is trusted.",
    "evaluator": "Done means the world says so. Off: done means the agent says so.",
    "stuck_detection": "Steps without progress are counted. Off: only the step limit stops a loop.",
    "circuit_breaker": "A service that keeps failing is left alone for a while. Off: every call finds out again.",
    "budget_reserve": "The worst case is set aside before a call. Off: the money is counted afterwards.",
    "receipts": "The bot knows what the model was already told. Off: a changed file is never mentioned.",
    "memory_putback": "A line lost from memory comes back. Off: a careless edit forgets for good.",
    "due_key": "Each planned time of an alarm can have one run. Off: each ring starts a new one.",
    "try_budget": "A run that kills its workers gets three tries. Off: it is handed out again at once, for ever.",
    "undo": "A job that cannot be finished is taken back, newest first. Off: it stays half done.",
    "program_version": "A run keeps the program that it began with. Off: whatever is live takes it over.",
    "release_gate": "A change must win on held-out cases. Off: it ships because it looks better.",
}


def all_on(**changed: bool) -> dict[str, bool]:
    unknown = set(changed) - set(GUARDS)
    if unknown:
        raise ValueError(f"no such guard: {', '.join(sorted(unknown))}")
    return {name: changed.get(name, True) for name in GUARDS}
