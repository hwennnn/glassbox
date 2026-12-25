-- Tables of the engine. Every statement can run again on a file that already has them.

CREATE TABLE IF NOT EXISTS counter(name TEXT PRIMARY KEY, n INTEGER NOT NULL);

-- One row. See lab/clock.py.
CREATE TABLE IF NOT EXISTS clock(id INTEGER PRIMARY KEY CHECK (id = 1), now REAL NOT NULL);

-- Switches for the whole lab, such as the kill switch and the address of the services.
CREATE TABLE IF NOT EXISTS setting(key TEXT PRIMARY KEY, value TEXT NOT NULL);

CREATE TABLE IF NOT EXISTS session(
    id TEXT PRIMARY KEY,
    lesson INTEGER,
    guards_json TEXT NOT NULL,
    model TEXT NOT NULL DEFAULT 'sim',
    settings_json TEXT NOT NULL DEFAULT '{}',
    budget_limit REAL,                          -- money shared by all runs of the session; null means no shared limit
    budget_reserved REAL NOT NULL DEFAULT 0,
    budget_used REAL NOT NULL DEFAULT 0,
    created_at REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS run(
    id TEXT PRIMARY KEY,
    session_id TEXT NOT NULL REFERENCES session(id),
    agent TEXT NOT NULL,
    goal TEXT NOT NULL,
    acceptance_json TEXT NOT NULL DEFAULT '[]',
    state TEXT NOT NULL CHECK (state IN ('ready','running','parked','needs_you','done','failed','cancelled')),
    step INTEGER NOT NULL DEFAULT 1,            -- the step being worked on
    version INTEGER NOT NULL DEFAULT 1,
    lease_owner TEXT,
    lease_gen INTEGER NOT NULL DEFAULT 0,       -- goes up at every takeover: the fencing token
    lease_expires_at REAL,
    pause_mode TEXT NOT NULL DEFAULT 'play',    -- play | paused | step | phase
    cancel_requested INTEGER NOT NULL DEFAULT 0,
    budget_limit REAL NOT NULL,
    budget_reserved REAL NOT NULL DEFAULT 0,
    budget_used REAL NOT NULL DEFAULT 0,
    budget_held REAL NOT NULL DEFAULT 0,        -- what this run still holds of the session's shared money
    wake_at REAL,
    wait_reason TEXT,
    outcome TEXT,                               -- 'taken_back': not done, and everything it did was undone
    config_version TEXT NOT NULL DEFAULT 'v1',
    parent_run_id TEXT,
    forked_at_step INTEGER,
    settings_json TEXT NOT NULL DEFAULT '{}',
    created_at REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS run_state ON run(state, session_id);

-- What was about to happen and what came back. The state of a run is these rows, read in order.
CREATE TABLE IF NOT EXISTS journal(
    run_id TEXT NOT NULL,
    seq INTEGER NOT NULL,
    op_id TEXT NOT NULL,
    step INTEGER NOT NULL,
    kind TEXT NOT NULL,                         -- deliver | model | tool | compact | note
    tool TEXT,
    phase TEXT NOT NULL CHECK (phase IN ('intent','held','paid','result','failed','unknown','reconciled')),
    lease_gen INTEGER NOT NULL,
    args_hash TEXT,
    payload_ref TEXT,
    event_seq INTEGER,                          -- the event written in the same transaction
    at REAL NOT NULL,
    PRIMARY KEY (run_id, seq)
);
CREATE INDEX IF NOT EXISTS journal_op ON journal(run_id, op_id);

CREATE TABLE IF NOT EXISTS event(
    seq INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id TEXT NOT NULL,
    run_id TEXT,
    step INTEGER,
    type TEXT NOT NULL,
    actor TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'ok',          -- ok | fail | skipped | unknown | info
    summary TEXT NOT NULL,
    payload_ref TEXT,
    at_sim REAL NOT NULL,
    at_real REAL NOT NULL,
    worker TEXT                                 -- which worker process wrote it; NULL for the server and the services
);
CREATE INDEX IF NOT EXISTS event_session ON event(session_id, seq);
CREATE INDEX IF NOT EXISTS event_run ON event(run_id, step);

CREATE TABLE IF NOT EXISTS blob(sha TEXT PRIMARY KEY, media TEXT NOT NULL, bytes BLOB NOT NULL);

CREATE TABLE IF NOT EXISTS manifest(
    call_id TEXT NOT NULL, run_id TEXT NOT NULL, step INTEGER NOT NULL, block_no INTEGER NOT NULL,
    layer TEXT NOT NULL, title TEXT NOT NULL, origin_event INTEGER, reason TEXT NOT NULL,
    tokens INTEGER NOT NULL, sha TEXT NOT NULL,
    cache TEXT NOT NULL CHECK (cache IN ('read','write','none')),
    changed TEXT NOT NULL CHECK (changed IN ('same','new','edited')),
    PRIMARY KEY (call_id, block_no)
);

CREATE TABLE IF NOT EXISTS dropped(
    call_id TEXT NOT NULL, layer TEXT NOT NULL, title TEXT NOT NULL, origin_event INTEGER,
    reason TEXT NOT NULL, tokens INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS dropped_call ON dropped(call_id);

CREATE TABLE IF NOT EXISTS model_call(
    call_id TEXT PRIMARY KEY, run_id TEXT NOT NULL, step INTEGER NOT NULL,
    purpose TEXT NOT NULL DEFAULT 'step',       -- step | compact, or another word of the caller
    model TEXT NOT NULL, mode TEXT NOT NULL,    -- sim | live
    request_ref TEXT NOT NULL,                  -- saved before sending
    reply_ref TEXT,                             -- null: we never saw an answer
    prefix_hash TEXT, broke_at_block INTEGER, broke_why TEXT,
    window INTEGER NOT NULL, reserved_output INTEGER NOT NULL, estimate INTEGER NOT NULL,
    tok_input INTEGER, tok_cached INTEGER, tok_written INTEGER, tok_output INTEGER,
    cost REAL, at REAL NOT NULL,
    prices_json TEXT                            -- what a token cost when this was sent. Prices change; a bill does not
);
CREATE INDEX IF NOT EXISTS model_call_run ON model_call(run_id, step);

-- The provider's side of prompt caching, simulated: which prefixes it still holds, and until when.
CREATE TABLE IF NOT EXISTS cache_entry(
    model TEXT NOT NULL, prefix_hash TEXT NOT NULL, expires_at REAL NOT NULL, PRIMARY KEY (model, prefix_hash)
);

CREATE TABLE IF NOT EXISTS compaction(
    id TEXT PRIMARY KEY, run_id TEXT NOT NULL, up_to_step INTEGER NOT NULL, up_to_event INTEGER NOT NULL,
    input_hash TEXT NOT NULL, summary_ref TEXT NOT NULL, tokens_before INTEGER, tokens_after INTEGER, at REAL NOT NULL,
    UNIQUE (run_id, up_to_event)                -- the same compaction twice is the same row
);

CREATE TABLE IF NOT EXISTS checkpoint(
    run_id TEXT NOT NULL, step INTEGER NOT NULL, journal_seq INTEGER NOT NULL,
    state_ref TEXT NOT NULL, state_hash TEXT NOT NULL, at REAL NOT NULL, PRIMARY KEY (run_id, step)
);

CREATE TABLE IF NOT EXISTS approval(
    id TEXT PRIMARY KEY, run_id TEXT NOT NULL, op_id TEXT NOT NULL,
    kind TEXT NOT NULL DEFAULT 'action',        -- action: may I? | outcome: did it land? | question
    tool TEXT, args_hash TEXT NOT NULL, args_ref TEXT NOT NULL,
    shown TEXT NOT NULL,                        -- the words the person saw
    state TEXT NOT NULL DEFAULT 'open',         -- open | approved | denied | used | expired | landed | not_landed | answered
    used_by TEXT,                               -- the call it was spent on
    answer TEXT, decided_by TEXT, policy_version TEXT NOT NULL, created_at REAL NOT NULL, expires_at REAL
);
CREATE INDEX IF NOT EXISTS approval_run ON approval(run_id, state);

CREATE TABLE IF NOT EXISTS evidence(
    id TEXT PRIMARY KEY, run_id TEXT NOT NULL, source TEXT NOT NULL, chunk_no INTEGER NOT NULL,
    text TEXT NOT NULL, trust TEXT NOT NULL,    -- owner | system | tool | untrusted
    origin_event INTEGER
);
CREATE INDEX IF NOT EXISTS evidence_run ON evidence(run_id);

CREATE TABLE IF NOT EXISTS wait(
    id TEXT PRIMARY KEY, run_id TEXT NOT NULL, kind TEXT NOT NULL,   -- timer | event | person
    match_json TEXT NOT NULL DEFAULT '{}', wake_at REAL,
    state TEXT NOT NULL DEFAULT 'open',         -- open | done
    reason TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS wait_open ON wait(state, run_id);

-- Things a run must be told at its next step: the owner's words, why it woke, what the evaluator found.
CREATE TABLE IF NOT EXISTS inbound(
    id TEXT PRIMARY KEY, run_id TEXT NOT NULL, kind TEXT NOT NULL, text TEXT NOT NULL,
    trust TEXT NOT NULL DEFAULT 'system', at REAL NOT NULL,
    delivered_step INTEGER                      -- null: not delivered yet
);
CREATE INDEX IF NOT EXISTS inbound_run ON inbound(run_id, delivered_step);

CREATE TABLE IF NOT EXISTS fault(
    id TEXT PRIMARY KEY, session_id TEXT NOT NULL, point TEXT NOT NULL,
    match_json TEXT NOT NULL DEFAULT '{}', times_left INTEGER NOT NULL
);

-- A process that drives runs. The row is for people; the lease on the run is what counts.
CREATE TABLE IF NOT EXISTS worker(
    id TEXT PRIMARY KEY, session_id TEXT NOT NULL, run_id TEXT NOT NULL, pid INTEGER,
    state TEXT NOT NULL,                        -- alive | frozen | gone
    started_at REAL NOT NULL, ended_at REAL, note TEXT,
    beat_at REAL                                -- real time of its last heartbeat, so that silence can be noticed
);
CREATE INDEX IF NOT EXISTS worker_run ON worker(run_id);

CREATE TABLE IF NOT EXISTS breaker(
    session_id TEXT NOT NULL, service TEXT NOT NULL, state TEXT NOT NULL DEFAULT 'closed',   -- closed | open | half_open
    recent TEXT NOT NULL DEFAULT '',            -- the last calls, o for ok and x for a fault
    opened_at REAL, probe_wins INTEGER NOT NULL DEFAULT 0, PRIMARY KEY (session_id, service)
);

CREATE TABLE IF NOT EXISTS volume(
    run_id TEXT PRIMARY KEY, state TEXT NOT NULL DEFAULT 'awake',    -- awake | asleep | lost
    changed_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS volume_checkpoint(
    id TEXT PRIMARY KEY, run_id TEXT NOT NULL, label TEXT NOT NULL, step INTEGER NOT NULL,
    journal_seq INTEGER NOT NULL,               -- how much of the journal this copy of the disk has seen
    files_json TEXT NOT NULL, at REAL NOT NULL
);

-- A version of how the agent behaves: rules text, thresholds, retry rule. Never edited in place.
-- The engine reads it at the start of a run; lab/improve writes new ones.
CREATE TABLE IF NOT EXISTS config(
    version TEXT PRIMARY KEY, body_json TEXT NOT NULL, state TEXT NOT NULL, created_at REAL NOT NULL DEFAULT 0
);

-- Which program is live in a session, and which one a run began with. See lab/programs.py.
CREATE TABLE IF NOT EXISTS release(
    session_id TEXT NOT NULL, number INTEGER NOT NULL, at REAL NOT NULL, PRIMARY KEY (session_id, number)
);
-- What rings when, and the one run that each planned time has. See lab/alarm.py.
CREATE TABLE IF NOT EXISTS alarm(
    session_id TEXT NOT NULL, scheduler TEXT NOT NULL, next_at REAL, missed INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (session_id, scheduler)
);
CREATE TABLE IF NOT EXISTS alarm_run(
    session_id TEXT NOT NULL, due REAL NOT NULL, run_id TEXT NOT NULL, PRIMARY KEY (session_id, due)
);
CREATE TABLE IF NOT EXISTS run_program(run_id TEXT PRIMARY KEY, number INTEGER NOT NULL);
