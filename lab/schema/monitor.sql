-- Alerts and the fleet. See lab/monitor/.

-- A rule of an alert as a person changed it. No row: the default in lab/monitor/alerts.py.
CREATE TABLE IF NOT EXISTS alert_rule(id TEXT PRIMARY KEY, threshold REAL NOT NULL, is_on INTEGER NOT NULL DEFAULT 1);

CREATE TABLE IF NOT EXISTS alert(
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    rule TEXT NOT NULL, subject TEXT NOT NULL,  -- the run, the approval or the worker. One alert for each
    run_id TEXT NOT NULL, session_id TEXT NOT NULL, step INTEGER,
    words TEXT NOT NULL, value REAL NOT NULL, threshold REAL NOT NULL,
    at_sim REAL NOT NULL, at_real REAL NOT NULL,
    seen_at REAL, over_at REAL,                 -- real time. Neither: it fired and nobody has looked
    UNIQUE (rule, subject)
);

-- A fleet is a session whose runs share a few workers.
CREATE TABLE IF NOT EXISTS fleet(
    session_id TEXT PRIMARY KEY, agents INTEGER NOT NULL, greedy INTEGER NOT NULL,
    at_most INTEGER NOT NULL,                   -- jobs of one agent at the same time. 0: no limit
    at_real REAL NOT NULL
);
-- A place for a worker. It takes one job after another, each in a process of its own.
CREATE TABLE IF NOT EXISTS fleet_place(
    session_id TEXT NOT NULL, n INTEGER NOT NULL, from_real REAL NOT NULL, to_real REAL, PRIMARY KEY (session_id, n)
);
CREATE TABLE IF NOT EXISTS fleet_shift(
    worker_id TEXT PRIMARY KEY, session_id TEXT NOT NULL, place INTEGER NOT NULL, run_id TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS fleet_shift_session ON fleet_shift(session_id);
