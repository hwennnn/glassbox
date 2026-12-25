-- The spans of all runs as one wide table. A copy: lab/traces/table.py makes it from the event log, and could make it
-- again from nothing. No run ever reads it.

CREATE TABLE IF NOT EXISTS span(
    id TEXT NOT NULL, parent TEXT, run_id TEXT NOT NULL, session_id TEXT NOT NULL,
    lesson INTEGER,                             -- copied from the session, so that a filter needs no join
    agent TEXT NOT NULL,
    step INTEGER, worker TEXT,
    name TEXT NOT NULL, kind TEXT NOT NULL, area TEXT NOT NULL, tool TEXT,
    title TEXT NOT NULL, says TEXT, detail TEXT,
    status TEXT NOT NULL, ended TEXT NOT NULL,
    bad INTEGER NOT NULL,                       -- 1: killed, frozen, failed, refused, or a check said no. The red part of a bar
    start REAL NOT NULL, end REAL, duration REAL, real_ms REAL NOT NULL,
    tok_in INTEGER NOT NULL, tok_cached INTEGER NOT NULL, tok_written INTEGER NOT NULL, tok_out INTEGER NOT NULL,
    cached_share REAL,                          -- null when nothing was sent
    cost REAL NOT NULL,
    marks TEXT NOT NULL,                        -- JSON: what was special
    search TEXT NOT NULL,                       -- all words of the span and its children, for the search box
    op_id TEXT, call_id TEXT, event_seq INTEGER NOT NULL,
    PRIMARY KEY (run_id, id)
) WITHOUT ROWID;
-- The Explore page asks for steps only, newest first, or by one of the numbers. event_seq makes every order total.
CREATE INDEX IF NOT EXISTS span_when ON span(start, event_seq) WHERE name = 'step';
CREATE INDEX IF NOT EXISTS span_cost ON span(cost, event_seq) WHERE name = 'step';
CREATE INDEX IF NOT EXISTS span_took ON span(duration, event_seq) WHERE name = 'step';
CREATE INDEX IF NOT EXISTS span_cached ON span(cached_share, event_seq) WHERE name = 'step';
CREATE INDEX IF NOT EXISTS span_tokens ON span(tok_in, event_seq) WHERE name = 'step';

-- One row for each special thing about a step, so that "all steps where a worker was killed" is a lookup.
CREATE TABLE IF NOT EXISTS span_mark(
    mark TEXT NOT NULL, run_id TEXT NOT NULL, span_id TEXT NOT NULL, PRIMARY KEY (mark, run_id, span_id)
) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS span_mark_run ON span_mark(run_id);

-- How far the copy has read the event log. One row.
CREATE TABLE IF NOT EXISTS span_upto(id INTEGER PRIMARY KEY CHECK (id = 1), seq INTEGER NOT NULL, version INTEGER NOT NULL);
