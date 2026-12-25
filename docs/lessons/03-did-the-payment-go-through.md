# 3. Did the payment go through?

**The bank did it and we never heard. Pay again, or not?**

`uv run python -m lab.lessons run 3`

The job: pay one invoice, then send a text. The worker is killed after the bank paid and before we read the answer. Later the text service does its work and never answers.

## What goes wrong

Variant 1 makes a new key for each try:

<!-- run 3 1 -->
```text
  ✗ fault.kill         Worker w-1 at service_committed_no_reply. SIGKILL: gone
    result             Settled (settle unknown). bank_pay: 200 OK. PAID INV-301: £120.00 to Dockside Paper.
  ✗ check              A rule is broken: nothing is paid twice: INV-301 £120.00 x2
WHAT THE WORLD SAYS
  payment  P-1   INV-301 £120.00 to GB11DOCK0001  by r1:1:0
  payment  P-2   INV-301 £120.00 to GB11DOCK0001  by r1:1:0
```

Variant 3 has good keys, but the retry comes two days later. The bank has forgotten the key by then. Paid twice again.

## How it works

A call can end in three ways, not two: done, not done, and **unknown**. No answer means unknown. The way out depends on what the other side can do for you:

- **Bank, within a day.** It remembers keys for 24 simulated hours. Send the same key again and you get the first answer back.
- **Bank, later.** Look the payment up by its reference first.
- **Mail.** No keys, but the outbox can be searched.
- **Texts.** No key and no search. Nobody can know. Ask a person. If you say "it landed", the tool itself writes the result, in the same words as a normal success. So the agent cannot take your yes for something weaker, and send again.

The key must name the thing you want, not the try:

<!-- code lab/tools/bank.py idempotency_key -->
```python
# The key names the intended action, not the attempt, so every attempt has the same one.
if ctx.session.on("idempotency_keys"):
    return ctx.op_id
```

And its age matters:

<!-- code lab/tools/bank.py settle_unknown -->
```python
first_try = min(entry.at for entry in journal.of(ctx.conn, ctx.run.id, ctx.op_id))
key_forgotten = clock.now(ctx.conn, ctx.session.id) - first_try >= KEY_LIFE
if key_forgotten and ctx.session.on("idempotency_keys"):
    found = _lookup(ctx, args)
    if found is not None:
        return found
return pay(ctx, args)
```

The bank also compares the arguments. The same key with another amount is refused, not answered.

## Open in the trace

- **Step 1, Actions** (variant 2). One operation, `r1:1:0`, and one row in the bank.
- **Step 3, What happened.** The badge says unknown, and the run asks you: did it arrive?
- **Bank, on the left** (variant 1). The second payment is marked 2×.

## What this does not solve

- "Not found" proves nothing if the first request is still on its way, or if a frozen worker can still send it ([lesson 4](04-two-workers-one-job.md)). Our bank handles a request at once. With a slow one, wait out its longest delay before you believe it.
- A person can be wrong about the text, too.
- What you get is *effectively once*: maybe tried twice, with one effect. No key gives you more than that.

## How real systems do it

- One payments API keeps the first answer for a key, compares the arguments, and may remove keys [after 24 hours](https://docs.stripe.com/api/idempotent_requests). There is a [draft standard](https://datatracker.ietf.org/doc/html/draft-ietf-httpapi-idempotency-key-header) for the header.
- [Queues and workflows](https://garden.hwendev.com/agent-infra-engineering/queues-and-workflows) and [Durable runs](https://garden.hwendev.com/ai-infra/durable-runs) explain keys well. Neither says that a key gets old. For an agent that sleeps for days, that is the part that bites.

## Questions

<details><summary>The call timed out. May you tell the model that it failed?</summary>

No. It would try again, with a new operation and a new key. Say unknown, and settle it first.
</details>

<details><summary>Why is the first try the one whose age counts?</summary>

The bank stored the key when it first saw it. A later try does not make it younger.
</details>

<details><summary>Why not always look the payment up, and forget about keys?</summary>

Between your look and your payment, another worker may pay. The key is checked by the bank, in the same transaction as the payment.
</details>
