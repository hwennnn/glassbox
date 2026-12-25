-- The stress page: every run of the matrix, one row each. The traces of the newer ones are in the tables of the engine.

CREATE TABLE IF NOT EXISTS stress_batch(        -- one press of the button
    batch INTEGER PRIMARY KEY,
    code TEXT NOT NULL,
    planned INTEGER NOT NULL,                   -- runs it was to do. The rows of stress_run say how many it did
    ended TEXT CHECK (ended IN ('done','stopped','broke'))  -- null: under way, or its process was killed
);
CREATE TABLE IF NOT EXISTS stress_run(
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    batch INTEGER NOT NULL,                     -- the press of the button it belongs to
    fault TEXT NOT NULL,                        -- the row: an id of lab/stress/rows.py
    side TEXT NOT NULL CHECK (side IN ('on','off')),    -- all protections on, or the one that matters off
    seed INTEGER NOT NULL,
    code TEXT NOT NULL,                         -- a hash of all of lab/, so that results of different code never mix
    version TEXT NOT NULL,                      -- the commit, for people
    at REAL NOT NULL, seconds REAL NOT NULL,    -- real time
    ok INTEGER,                                 -- 1: the world is right. 0: it is not. null: the run did not finish
    words TEXT NOT NULL,                        -- what the world looks like after
    steps INTEGER, asked INTEGER,
    session_id TEXT, run_id TEXT, step INTEGER, -- the trace, and the step to open. null: not kept
    facts_json TEXT NOT NULL DEFAULT '{}'
);
CREATE INDEX IF NOT EXISTS stress_run_cell ON stress_run(code, fault, side, id);
