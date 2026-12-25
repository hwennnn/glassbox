# How a trace is made

A trace is one run told as a tree of spans. A **span** is something with a start and an end: a step, a model call, a tool, one try of that tool. This page says how the lab makes one, how a real platform does it, and what is left out here.

```mermaid
flowchart LR
  W[worker] -- "one line, the moment it is true" --> E[(event log)]
  E -- "worked out again, run by run" --> S[(span table)]
  S --> T[trace: one run]
  S --> X[explore: all steps]
  S --> Q[SQL]
  J[(journal, model calls, world)] --> Q
```

## Events first, spans later

The worker never writes a span. It writes events, one line at the moment something is true. The reason is the crash: a killed worker cannot come back to close what it opened. A design that saves a span when it ends would lose the most interesting one.

So `lab/traces/spans.py` works spans out afterwards. A span begins at one event and ends at another. If the second never came, the span says `unknown`. It does not guess.

Four rules follow:

- **A step cut by a crash is two spans**, one for each worker, with the same step number. That is why each event says which worker wrote it.
- **A retry is a span of its own**, below the tool call. So is the wait before it. One bar with "2 tries" would hide where the time went.
- **Some things belong to no step**: a kill, a take-over, a sleep, your yes. They have no parent and are drawn across the page.
- **A time nobody wrote down is not shown.** Runs from before a column existed have an empty place there.

Titles are made in one file, `lab/traces/titles.py`, on the server. So chat, tree and table use the same words.

Two warnings about the times. They are simulated: a bank call takes two seconds because the lab says so. And all runs share one clock, so when two runs work at once, a call can look longer because the other run moved the clock meanwhile.

## The table is a copy

<!-- code lab/traces/table.py rebuild -->
```python
conn.execute("DELETE FROM span WHERE run_id = ?", (run_id,))
conn.execute("DELETE FROM span_mark WHERE run_id = ?", (run_id,))
rows = [_row(span, run, lesson, found) for span in found]
```

A run with new events gets all its spans made again. That is more work than changing one row, but it cannot end half right. Delete the whole table and it comes back from the log. No run ever reads it, so a mistake here can spoil a picture and never a payment.

A real platform cannot be so calm. It gets spans from other people's processes, often has no event log below them, and has far too many to make anything again at each read.

## Late data

Here an event gets its number under the write lock. So there is no event with a low number still on its way, and "I have read up to 812" is enough to remember.

Over a network, that is false. Children come before their parent. A batch comes twice, because the answer to the first one was lost: lesson 3 again, with spans in place of payments. So a real platform needs:

- **An id made by the sender**, so that the same span sent twice is one span.
- **A tree that can be drawn with holes**: a parent that is not there yet, a root that may never come.
- **A rule for "finished"**, usually some quiet time. Whatever is computed from a finished trace, such as its cost, must be computed again when a late span turns up.

## One wide table

`lab/schema/trace.sql` has one row for each span and a column for everything you may want to filter by, even if it is a copy: the lesson belongs to the session and stands in each row all the same. No join is needed to ask a question.

In a **column store** that is the right shape, for three reasons:

1. Each column is stored by itself. "Sum the cost by day" reads two columns out of sixty, and the wide row costs nothing.
2. Values in one column look alike, so they pack very small. A tool name repeated a million times is almost free. That is why copying is cheap there.
3. Rows are sorted by a key you choose, with a small index that has one entry per some thousand rows. A question that follows the key skips nearly everything. One that does not reads the whole column. So the order of the table is the biggest decision, and it is made for the most common question.

This lab uses SQLite, a **row store**. It reads whole rows, so it needs a real index for each way to sort. The indexes here cover steps only, which are an eighth of the spans. With 50,000 generated events (28,083 spans, 3,515 steps), one Explore question took between 4 and 75 ms on a laptop. With a billion spans it would not work, and a column store would.

A column store pays elsewhere. Changing one row is slow, so a correction is written as a newer row, and the two become one later, in the background. Until then **a plain count sees both**. You must ask for the newest version of each span, every time.

## Columns and blobs

| In a column | In a blob |
|---|---|
| Everything you filter, group, sort or sum: time, status, tool, tokens, cost, worker | What you only read after you found the row: the prompt, the reply, a tool's answer |
| Short text for the list: the title, one sentence | The full text |

A prompt can be larger than all other columns of its row together, and an agent sends almost the same one at every step. The lab stores each block of a prompt once, under the hash of its bytes, and a call keeps only a list of its blocks. This list is also what lets you ask what each part of the context cost.

The price: the search box finds titles, arguments, short results and the agent's sentences. It does not look into prompts.

## Sampling

The lab keeps everything. A real platform with much traffic often keeps a part:

- **Decide at the start** (head): cheap, and all spans of a trace agree. But nobody knows yet that this is the run that will fail.
- **Decide at the end** (tail): keep all failures, all slow and all costly runs, and a few of the rest. Now you must hold every span until the trace is over, and an agent that sleeps for two days is not over.

Two things to keep in mind. Keep or drop **whole traces**; half a tree misleads. And write the rate into the row, or every sum you make later is wrong. Money should not come from a sample at all: count it before you drop anything.

A trace is also not a journal. A trace may lose rows and still be useful. The journal decides whether to pay again, so it may not lose one. Never build the second on the first.

## SQL, and why "only SELECT" is not one check

The SQL page can read eleven views and nothing else. `lab/traces/sql.py` has four walls, since each one has a hole that another covers:

- The files are opened **read only**.
- The **first word** is checked. SQLite asks its authorizer about nearly everything, but not about `VACUUM INTO`, which writes a full copy of the database to any path.
- The **authorizer** allows each view its own columns. The name of the view is not enough: `WITH steps AS (SELECT … FROM secret)` is reported under the name `steps` too.
- A **limit** on time, rows, bytes and memory. Everything joined with everything is a correct SELECT. SQLite can be asked to stop, but it looks only between two of its own instructions, and one search in a long text can take seconds. So each question runs in a process of its own, which is killed when its time is over.

Try the six ready questions first. The one about payments compares two books: the journal has two attempts, the bank has one row. The bank is the proof.

## What this lab leaves out

- **The road in**: batches, compression, a queue, retries, a full disk at the other side, a sender that lies.
- **Many customers**: here one person sees all. A platform puts the customer in the key of the table and in every question.
- **Traces across services**: a real call hands its trace id to the next service. Here only the operation id goes along, and the world's rows keep it.
- **Getting rid of data**: how long to keep it, and removing one person's data from columns, blobs and copies.
- **Hiding secrets** before they are stored. All names here are made up.

## Compared with the guide

- [Data models for spans](https://garden.hwendev.com/agent-infra-engineering/span-data-models): right, and the best page to read next. Its key is project, trace, span. A retry is a new span there too.
- [Trace ingestion](https://garden.hwendev.com/agent-infra-engineering/otel-trace-ingestion): right about batches, size limits and duplicates. Its list of answers to try again **misses 408**. [The protocol](https://opentelemetry.io/docs/specs/otlp/) names 408, 429, 502, 503 and 504, and says that other errors must not be tried again.
- [Schema for traces](https://garden.hwendev.com/agent-infra-engineering/clickhouse-trace-schema), two things:
  - Its table sorts by project, hour, name and start time, **without the span id**, in an engine that never merges rows. So a batch sent twice stays there twice. Do not mend it by only changing to the [replacing engine](https://clickhouse.com/docs/reference/engines/table-engines/mergetree-family/replacingmergetree): that one treats rows with an equal sort key as one row, so two different spans with the same name and start would become one. The span id must be in the key.
  - It calls phrase search in the text index experimental. [The reference](https://clickhouse.com/docs/reference/engines/table-engines/mergetree-family/textindexes) now says beta.
- [Correct queries](https://garden.hwendev.com/agent-infra-engineering/clickhouse-query-correctness): right that duplicates go away only at some later merge, and that a question must handle them itself. Its paging sorts by start time and span id, which is not how the table of the schema page is sorted. The result is correct, but slow.
