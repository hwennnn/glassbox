-- What a person tried on one step in the Playground. Only the model was asked: no run, bill or service knows of it.
CREATE TABLE IF NOT EXISTS playground_try(
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id TEXT NOT NULL, step INTEGER NOT NULL,
    changes TEXT NOT NULL,                      -- JSON: which blocks were off, edited, or put back
    mode TEXT NOT NULL,                         -- sim | live
    answer TEXT,                                -- JSON. Missing: a live model was asked and never answered
    cost REAL NOT NULL,                         -- for live, the worst case until the answer is here
    at_real REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS playground_try_step ON playground_try(run_id, step);
