# 13. A bot with a home

**The bot was started weeks ago. You edit its files today. How does it find out?**

`uv run python -m lab.lessons run 13`

Pip answers the owner in one chat that never ends. Its home is a folder: SOUL.md says how to behave, MEMORY.md holds notes. You ask for a date, then forbid promises in SOUL.md, then ask again.

## What goes wrong

Variant 1 never tells the model that the file changed:

<!-- run 13 1 -->
```text
    decide             I answer: The book boxes will be here on Tuesday. It asks for: say
    bot.file_edited    SOUL.md: added '- Never promise a delivery date.'
    decide             I answer: The wrapping paper will be here on Tuesday. It asks for: say
```

The file is right. The model still holds the copy it got at launch, and nothing in its context says that the copy is old.

## How it works

The launch prompt is built once and never edited. An edit would change the first bytes of every later call, and the whole prompt cache with them ([lesson 6](06-the-price-of-a-changed-byte.md)).

So the bot keeps a **receipt** for each file: a hash of what the model was told. Before each turn, code compares it with the disk:

<!-- code lab/bot/receipts.py updates -->
```python
for key, text in on_disk.items():
    receipt = receipts.get(key)
    if receipt is None:
        why = "no receipt: a compaction cleared it, so say it all again"
        ...
    elif receipt["hash"] != sha(text):
        why = f"told {receipt['hash'][:8]}, on disk {sha(text)[:8]}"
        body = _changed(key, ctx.get(receipt["text_ref"]), text)
```

The change then stands in front of your next message. SOUL.md is sent whole, because a diff of instructions is easy to misread. MEMORY.md goes as added and removed lines.

A compaction rewrites the context, so nobody knows what is left in it. The receipts are cleared, and all files are told again:

<!-- run 13 2 -->
```text
    bot.update_told    SOUL.md changed: told 4b9aabc5, on disk 99d13970
    reply.silent       NO_REPLY: the bot looked and has nothing to say
    receipts.cleared   Compaction: the bot no longer knows what the model holds
    bot.update_told    SOUL.md, in full: no receipt: a compaction cleared it, so say it all again
```

**Replies** are written down before they are sent. If the worker dies in between, the row says *unknown*, and nothing is sent again by itself:

<!-- run 13 3 -->
```text
  ✗ fault.kill         Worker w-1 at service_committed_no_reply. SIGKILL: gone
  ? reply.unknown      r1:1:0: the worker died after writing this down; it may or may not have been sent
```

## Open in the trace

- **Step 2, Context** (variant 2). The launch prompt still has the old SOUL.md. The new one stands just before your message.
- **On disk, and what the model holds**, in the bot's view. Edit SOUL.md there and see the two differ.
- **Step 4.** Your "thanks" gets NO_REPLY. The model was called and paid for; nothing was sent.
- **Step 5.** The compaction, then the files again, before the same call goes out.

## What this does not solve

- A receipt proves that the text was in the prompt. It does not prove that the model obeys it.
- The old SOUL.md stays in the launch prompt. Two versions stand there, and the model must believe the later one.
- The stranger's mail stands in a fence, with a mark on each line. For the model that is a label, not a wall. The wall is code: a payment that goes back to a stranger's words asks you first ([lesson 15](15-memory-that-lies.md)).

## How real systems do it

- [Persistent agents](https://garden.hwendev.com/ai-infra/persistent-agents) covers agents that live long and wake by themselves.
- Orca keeps the same kind of receipts, and [clears them at a compaction](https://github.com/stablyai/orca/blob/fe255ac5211564f02045e323c7725012e79752de/src/main/bots/bot-turn-given.ts#L143-L157). [How a bot like Orca's is built](../ORCA-BOTS.md) follows a message through it.

## Questions

<details><summary>Why not put the current SOUL.md into the prompt at every call?</summary>

It is simple and always right. But each edit changes the start of the prompt, so everything behind it is paid at full price again.
</details>

<details><summary>A compaction happens while a call is in flight. May that call still write a receipt?</summary>

No. The receipt would describe a context that is gone. Each compaction raises a number, and a receipt with the old number is not written.
</details>

<details><summary>Why not send the unknown reply again, to be safe?</summary>

The chat app has no key and no search, so you could get it twice. For a reply that is only ugly. The same code would also send "yes, pay it" twice.
</details>
