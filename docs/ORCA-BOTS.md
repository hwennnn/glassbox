# How a bot like Orca's is built

Orca is an app with chat bots that live for months. This page follows one message through such a bot, and then the bad days: compaction, crash, a late worker, the night. Beside each part stands what Glassbox does in small.

**Where this comes from.** [Orca](https://github.com/stablyai/orca) is open source (MIT). We read one commit, `fe255ac`, and ran nothing. So this is what the code says, not what we saw it do. No Orca code is copied here; the ideas are rebuilt, with thanks.

- A sentence with a link was **read in the code** at that place.
- **Inferred** means: our reading, no line says it.
- **Not found** means: we did not find it or did not open it. It may well exist.

## The picture

```picture
 you        mail, timers, item changes, worker reports
  |                          |
  v                          v
+---------------------------------+
| queue: saved first              | <------------------+
+---------------------------------+                    |
                | when the chat is free                |
                v                                      |
+---------------------------------+   SOUL.md          |
| compare the receipts            | <-MEMORY.md <--+   |
| with the files                  |   rules        |   |
+---------------------------------+                |   |
                | what changed + your message      |   |
                v                                  |   |
+---------------------------------+                |   |
| model turn                      | <-> tools      |   |
| on a launch prompt never edited | --> workers ---|---+
+---------------------------------+     (report)   |
                |                                  |
                v                                  |
      turn end: lost notes are put back -----------+
                |
                v
      something to say?  yes: reply   NO_REPLY: silence

 A compaction clears the receipts, so all files are told again.
```

One idea holds most of it together (inferred): **the model's context is a cache that the bot does not control.** So the facts live elsewhere, and a receipt says what the model was last told.

## One message, step by step

### 1. The queue

**Orca.** Each chat has [one delivery loop](https://github.com/stablyai/orca/blob/fe255ac5211564f02045e323c7725012e79752de/src/main/native-chat/agent-session-wire/delivery/structured-agent-session-delivery-loop.ts#L42-L164). It works out the next step from saved state. Three things [hold the queue](https://github.com/stablyai/orca/blob/fe255ac5211564f02045e323c7725012e79752de/src/main/native-chat/agent-session-wire/delivery/structured-agent-session-queued-gate.ts#L13): the chat is blocked, a question to you is open, or a turn is running. Plain status mail [waits two seconds](https://github.com/stablyai/orca/blob/fe255ac5211564f02045e323c7725012e79752de/src/main/runtime/orchestration/mailbox/structured-mail/structured-mail-coalesce.ts#L13-L21) for company before it wakes an idle chat. "Send now" and some mail [may join a running turn](https://github.com/stablyai/orca/blob/fe255ac5211564f02045e323c7725012e79752de/src/main/native-chat/agent-session-wire/delivery/structured-agent-session-queued-gate.ts#L12).

**Glassbox.** `lab/bot/mailbox.py`: mail is a row, a delivery is a batch, and the same batch is handed again until it is confirmed. Small news waits two seconds, urgent mail does not.

**Different.** New mail joins a turn that is running, at its next step. Only the bot without workers in [lesson 14](lessons/14-busy-but-it-answers.md) holds it until the turn ends, as Orca does with most messages.

### 2. The receipts

**Orca.** Before each turn it [reads the files, live work and recent chats](https://github.com/stablyai/orca/blob/fe255ac5211564f02045e323c7725012e79752de/src/main/bots/bot-turn-context.ts#L150-L223), and sends only what is new. Changed rules go [in front of the next message](https://github.com/stablyai/orca/blob/fe255ac5211564f02045e323c7725012e79752de/src/main/bots/bot-turn-rules-update.ts#L105-L119). SOUL.md goes whole, MEMORY.md as [added and removed lines](https://github.com/stablyai/orca/blob/fe255ac5211564f02045e323c7725012e79752de/src/main/bots/bot-turn-memory-update.ts#L89-L131), or whole if that is shorter.

**Glassbox.** `lab/bot/receipts.py`, the same rule for three texts: rules, SOUL.md, MEMORY.md. [Lesson 13](lessons/13-a-bot-with-a-home.md) switches it off.

**Left out.** Topic files, skills (Pip has none; [lesson 17](lessons/17-know-how-on-demand.md) shows them with another agent), the list of recent chats.

### 3. The launch prompt

**Orca.** It is put together [in a fixed order](https://github.com/stablyai/orca/blob/fe255ac5211564f02045e323c7725012e79752de/src/main/bots/bot-preamble.ts#L198-L204): who you are, the rules, SOUL.md, the name, MEMORY.md. MEMORY.md is marked as [notes to consult, not instructions](https://github.com/stablyai/orca/blob/fe255ac5211564f02045e323c7725012e79752de/src/main/bots/bot-preamble.ts#L171-L177), and only its [first 200 lines](https://github.com/stablyai/orca/blob/fe255ac5211564f02045e323c7725012e79752de/src/shared/bot-memory-lines.ts#L8) are loaded.

**Why it is never edited** (inferred): a changed first byte costs the whole prompt cache. No comment we read gives that reason.

**Glassbox.** `lab/bot/home.py` builds it once, and the exact text is saved. In the app, step 1 shows it.

It loads the first 200 lines of MEMORY.md too, and says how many are left out.

### 4. The turn, tools and workers

**Orca.** Long work goes to other agents. A **task** is the work, a **dispatch** is [one attempt at it](https://github.com/stablyai/orca/blob/fe255ac5211564f02045e323c7725012e79752de/src/main/runtime/orchestration/db/schema/create-graph-tables-sql.ts#L152-L212). A message to a busy worker steers it; a message to a finished one [becomes its next task](https://github.com/stablyai/orca/blob/fe255ac5211564f02045e323c7725012e79752de/src/main/runtime/rpc/methods/orchestration/messaging/worker-follow-up.ts#L5-L6), in its saved conversation if there is one. **Items** are the list you see. If one is "in progress" and [nothing runs for it](https://github.com/stablyai/orca/blob/fe255ac5211564f02045e323c7725012e79752de/src/main/bots/bot-active-work.ts#L64-L66), code notices and [the bot is told](https://github.com/stablyai/orca/blob/fe255ac5211564f02045e323c7725012e79752de/src/main/bots/bot-idle-items-note.ts#L48-L69).

**Glassbox.** `lab/bot/workers.py` and `lab/bot/items.py`. A worker is a run with its own journal and lease, so you can kill it and look. [Lesson 14](lessons/14-busy-but-it-answers.md).

**Left out.** Git worktrees, terminals, several kinds of agents, links from items to pull requests. How Orca creates a worktree with git: not found.

### 5. Turn end: memory

**Orca.** It keeps its own record of MEMORY.md. A line that a rewrite lost is [put back](https://github.com/stablyai/orca/blob/fe255ac5211564f02045e323c7725012e79752de/src/main/bots/bot-memory-record.ts#L325-L336). The only ways out are [settings, forget and undo](https://github.com/stablyai/orca/blob/fe255ac5211564f02045e323c7725012e79752de/src/main/bots/bot-memory-record.ts#L1-L3). What the bot wrote itself is not told to it again, but a line that was put back [is news to it](https://github.com/stablyai/orca/blob/fe255ac5211564f02045e323c7725012e79752de/src/main/bots/bot-turn-end-memory.ts#L120-L125).

**Glassbox.** `lab/memory/notes.py`, called when a step ends. Facts that steer money are kept apart, in a table with a source for each value: `lab/memory/provenance.py`. [Lesson 15](lessons/15-memory-that-lies.md).

**Not found in Orca:** a search that scores facts for each message, as `lab/memory/recall.py` does. What we read loads MEMORY.md and lists topic files.

### 6. Reply, or silence

**Orca.** If the whole last message is `NO_REPLY`, [the bot stays silent](https://github.com/stablyai/orca/blob/fe255ac5211564f02045e323c7725012e79752de/src/shared/bot-quiet-result.ts#L9-L27). Beside other words it does not count. When a timer starts the run, code [sends the last message on](https://github.com/stablyai/orca/blob/fe255ac5211564f02045e323c7725012e79752de/src/main/bots/bot-run-results.ts#L184-L268) to a chat, a channel, or nowhere.

**Not found:** the code that hands the last message of an ordinary chat turn to a chat app, and the call that leaves the machine.

**Glassbox.** `lab/bot/sends.py`. The reply is a tool call, `say`, so it goes through the same journal as a payment.

**Left out.** Threads, reactions, files, more than one place to answer.

## The bad days

### Compaction

**Orca.** A compaction may have dropped what the bot was told, [so it is told again](https://github.com/stablyai/orca/blob/fe255ac5211564f02045e323c7725012e79752de/src/main/native-chat/agent-session-wire/host/structured-agent-session-compacted-context.ts#L4): the receipts [are cleared](https://github.com/stablyai/orca/blob/fe255ac5211564f02045e323c7725012e79752de/src/main/bots/bot-turn-given.ts#L143-L157). Rules from the launch prompt survive; a rules *update* [may not](https://github.com/stablyai/orca/blob/fe255ac5211564f02045e323c7725012e79752de/src/main/runtime/agent-session/records/agent-session-instructions-receipt.ts#L118-L134). A turn that was in flight [cannot write an old receipt](https://github.com/stablyai/orca/blob/fe255ac5211564f02045e323c7725012e79752de/src/main/bots/bot-turn-context.ts#L183-L190). And a big idle chat is compacted [before its cache runs out](https://github.com/stablyai/orca/blob/fe255ac5211564f02045e323c7725012e79752de/src/main/native-chat/agent-session-wire/recovery/structured-agent-session-idle-compaction.ts#L28-L38), while reading it is still cheap (the reason is inferred).

**Glassbox.** The same, with one difference. Orca tells the files again on the next turn. Our compaction happens in the middle of a step, so we tell them before that same call goes out. Otherwise one answer would be given without them.

**Left out.** Compacting an idle chat early.

### Crash

**Orca.** What goes to the model is a row before it is sent, in one of [four states](https://github.com/stablyai/orca/blob/fe255ac5211564f02045e323c7725012e79752de/src/shared/agent-session/journal/agent-session-journal-types.ts#L403-L411): pending, accepted, rejected, unknown. After a restart, a pending row [becomes unknown](https://github.com/stablyai/orca/blob/fe255ac5211564f02045e323c7725012e79752de/src/main/native-chat/agent-session-journal/submissions/journal-pending-submission-recovery.ts#L11-L42), unless there is proof that it was refused. The model is told to [check its last action](https://github.com/stablyai/orca/blob/fe255ac5211564f02045e323c7725012e79752de/src/shared/agent-session/lifecycle/stopping/agent-session-restart-continuation.ts#L1-L7) before it goes on. A chat has one owner by a [lease of 180 seconds](https://github.com/stablyai/orca/blob/fe255ac5211564f02045e323c7725012e79752de/src/main/runtime/agent-session/records/agent-session-record-store.ts#L71). An old lease alone is not enough to take over: [proof is needed](https://github.com/stablyai/orca/blob/fe255ac5211564f02045e323c7725012e79752de/src/shared/agent-session/lifecycle/leases/agent-session-lease-adjudication.ts#L5-L14) that the owner is dead.

**Glassbox.** The same four states, but for replies going *out*. For tools we go further: each effect has an intent and a result in the journal, and code settles the open ones with the service ([lesson 3](lessons/03-did-the-payment-go-through.md)). A lease here ends after 30 simulated seconds, and the next worker takes over without proof. That is safe only because the store refuses writes with an old lease number ([lesson 4](lessons/04-two-workers-one-job.md)).

**The limit, for both.** Mail can come twice, and stable ids catch the copies. A shell command that ran just before the crash is nobody's row. In Orca the model is asked to look (inferred: there is no other guard for it).

### A worker's report

**Orca.** A report must name its task, its dispatch and its outcome, and come from the right worker, [or it is refused with a reason](https://github.com/stablyai/orca/blob/fe255ac5211564f02045e323c7725012e79752de/src/main/runtime/orchestration/workers/lifecycle/lifecycle-reconciliation.ts#L163-L257). After [three failed attempts](https://github.com/stablyai/orca/blob/fe255ac5211564f02045e323c7725012e79752de/src/main/runtime/orchestration/db/dispatch-context/dispatch-circuit-breaker.ts#L1) the task fails. A change to an item and the mail it owes are [one row](https://github.com/stablyai/orca/blob/fe255ac5211564f02045e323c7725012e79752de/src/main/bots/bot-items-schema.ts#L63-L75), so a crash cannot keep one and lose the other.

**Glassbox.** The same rules in `lab/bot/workers.py`. One addition: nobody has to send the report. When a worker's run is over, code sees it and reports.

### The night

**Orca.** Once a night a run [without tools](https://github.com/stablyai/orca/blob/fe255ac5211564f02045e323c7725012e79752de/src/main/bots/bot-memory-tidy-up.ts#L1-L2) reads new chats and drafts a tidier memory. It reads [only turns that were yours](https://github.com/stablyai/orca/blob/fe255ac5211564f02045e323c7725012e79752de/src/main/bots/bot-memory-tidy-up.ts#L265-L291). Code [checks the draft](https://github.com/stablyai/orca/blob/fe255ac5211564f02045e323c7725012e79752de/src/main/bots/bot-memory-tidy-up-draft.ts#L106-L207): lines must be real copies, undated lines stay, only a part may go. If a chat changed one of the lines meanwhile, [the draft is refused](https://github.com/stablyai/orca/blob/fe255ac5211564f02045e323c7725012e79752de/src/main/bots/bot-memory-tidy-up-draft.ts#L214-L221). Timers and one-time waits are saved rows; the next try is [worked out from them](https://github.com/stablyai/orca/blob/fe255ac5211564f02045e323c7725012e79752de/src/shared/automation-once.ts#L103-L159), so no timer can be lost.

**Glassbox.** `lab/memory/tidy_run.py` drafts and `lab/memory/consolidate.py` checks. The draft is a run like any other, with its prompt, its cost and its step. One failed rule refuses all of it, where Orca drops a line that looks like a secret and keeps the rest. We added a check that a joined line is about the same names.

**Left out.** Reading the chats. Ours reads only MEMORY.md, so it can tidy and never learn.

## Also left out

- **Who is asking.** Orca sorts each turn by [audience](https://github.com/stablyai/orca/blob/fe255ac5211564f02045e323c7725012e79752de/src/main/bots/bot-turn-audience.ts#L16-L45): owner, teammates, guests, others. Glassbox knows the owner and strangers. The full check of who may write to an Orca bot: not found.
- **Looking around.** A background run that may only read, held to it [where tools are called](https://github.com/stablyai/orca/blob/fe255ac5211564f02045e323c7725012e79752de/src/main/bots/bot-look-around-policy.ts#L1-L2).
- **Closing an item** with open pull requests [is refused](https://github.com/stablyai/orca/blob/fe255ac5211564f02045e323c7725012e79752de/src/main/bots/bot-item-close-guard.ts#L191-L218). We check only for live workers.

And one thing that Glassbox has and we did not look for in Orca: a gate for changes to the bot itself ([lesson 16](lessons/16-getting-better-and-proving-it.md)).

## What I would copy, and what I would do differently

**Copy:**

1. **Receipts.** They cost one hash for each file, and they end the "I changed the file and it did not listen" kind of bug.
2. **Unknown as a state you can see.** "Failed" makes someone send again. "Sent" makes someone stop looking. Both are guesses.
3. **Memory that only code can shrink.** Models drop lines and do not notice. Two lines came back in one turn of lesson 15.
4. **Drafts without tools.** A run that can only write text can at worst write bad text, and code reads it before it counts.
5. **Facts instead of promises.** "Is anything running for this?" is a query. Do not ask the model.

**Do differently:**

1. **Save who said it, with each fact.** Orca [marks a new line](https://github.com/stablyai/orca/blob/fe255ac5211564f02045e323c7725012e79752de/src/main/bots/bot-memory-record.ts#L313-L334) with the outside source it came from, and limits what the night may read. Before money moves I want the source beside the value, and code that asks for it. A label in the prompt is a request.
2. **A journal for effects, not only for messages.** "Check whether your last action completed" is good advice to a model. For a payment, code should check. This works only for tools you own; for a free shell, Orca's way is the honest one.
3. **Refuse a bad night's draft whole.** If one line is wrong, I trust the others less. The cost is a tidy-up that comes a day later.
4. **Load less memory, and show what was left out.** 200 lines in each prompt is simple and never misses a line it holds. With many facts I would search, and keep the near misses in the trace. The price is real: a search can miss.
5. **Prove changes to the rules.** Rules grow one accident at a time. Freeze the accidents as cases, and compare old and new on them before a new rule stays.

For the first two, start with a bot that can spend money. For one that only talks, Orca's way is enough, and simpler.
