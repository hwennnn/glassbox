-- Tables of the long-lived bot, its memory, and the improvement loop.
-- Every id is text and unique in the whole file. Times are simulated seconds.

-- One conversation of one bot. The model's context belongs to the chat, not to the process.
CREATE TABLE IF NOT EXISTS chat (
  id          TEXT PRIMARY KEY,
  session_id  TEXT NOT NULL,
  agent       TEXT NOT NULL,
  name        TEXT NOT NULL,
  home        TEXT NOT NULL,               -- folder on the volume
  launch_ref  TEXT,                        -- the launch prompt, built once
  launch_json TEXT,                        -- its parts, for the screen
  context_gen INTEGER NOT NULL DEFAULT 1,  -- +1 at each compaction: old receipts are void
  reader_gen  INTEGER NOT NULL DEFAULT 0,  -- the newest lease that read the mailbox; older ones are refused
  run_id      TEXT,                        -- the run that answers in this chat
  created_at  REAL NOT NULL,
  UNIQUE (session_id, agent)
);

-- What the model was told, one row per thing. No row means: we do not know, so say it again.
CREATE TABLE IF NOT EXISTS receipt (
  chat_id  TEXT NOT NULL,
  key      TEXT NOT NULL,                  -- 'rules', 'SOUL.md', 'MEMORY.md'
  hash     TEXT NOT NULL,
  text_ref TEXT NOT NULL,
  told_by  TEXT NOT NULL CHECK (told_by IN ('launch','update','own_write')),
  at       REAL NOT NULL,
  PRIMARY KEY (chat_id, key)
);

-- Every version of a home file we have seen, and who wrote it.
CREATE TABLE IF NOT EXISTS home_version (
  id       INTEGER PRIMARY KEY AUTOINCREMENT,
  chat_id  TEXT NOT NULL,
  path     TEXT NOT NULL,
  hash     TEXT NOT NULL,
  text_ref TEXT NOT NULL,
  by       TEXT NOT NULL,
  at       REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS mail (
  id           TEXT PRIMARY KEY,           -- chosen by the sender, so sending twice is one row
  session_id   TEXT NOT NULL,
  to_addr      TEXT NOT NULL,
  from_addr    TEXT NOT NULL,
  type         TEXT NOT NULL,
  body_ref     TEXT NOT NULL,
  trust        TEXT NOT NULL,
  state        TEXT NOT NULL DEFAULT 'queued' CHECK (state IN ('queued','handed','acked')),
  delivery_id  TEXT,
  origin_event INTEGER,
  because      TEXT NOT NULL DEFAULT '',
  at           REAL NOT NULL
);

-- A batch handed to a reader. It is handed again, unchanged, until it is acknowledged.
CREATE TABLE IF NOT EXISTS delivery (
  id         TEXT PRIMARY KEY,
  session_id TEXT NOT NULL,
  to_addr    TEXT NOT NULL,
  reader_gen INTEGER NOT NULL,
  state      TEXT NOT NULL CHECK (state IN ('open','acked')),
  times      INTEGER NOT NULL DEFAULT 1,
  handed_at  REAL NOT NULL
);
CREATE UNIQUE INDEX IF NOT EXISTS one_open_delivery ON delivery (session_id, to_addr) WHERE state = 'open';

-- A reply on its way out. The row is written before the send.
CREATE TABLE IF NOT EXISTS send (
  id         TEXT PRIMARY KEY,
  session_id TEXT NOT NULL,
  chat_id    TEXT NOT NULL,
  to_addr    TEXT NOT NULL,
  text       TEXT NOT NULL,
  state      TEXT NOT NULL CHECK (state IN ('pending','accepted','rejected','unknown','silent')),
  why        TEXT NOT NULL,
  run_id     TEXT,
  step       INTEGER,
  at         REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS item (
  id            TEXT PRIMARY KEY,
  session_id    TEXT NOT NULL,
  title         TEXT NOT NULL,
  done_means    TEXT NOT NULL,
  status        TEXT NOT NULL CHECK (status IN ('planned','working','waiting','needs_you','done','cancelled')),
  version       INTEGER NOT NULL DEFAULT 1,
  question_json TEXT,                       -- the open question, or null
  noted_version INTEGER                     -- the version for which "nothing is running" was said
);

-- A change to an item, and the mail that change owes, are the same row.
CREATE TABLE IF NOT EXISTS item_event (
  id      INTEGER PRIMARY KEY AUTOINCREMENT,
  item_id TEXT NOT NULL,
  kind    TEXT NOT NULL,
  actor   TEXT NOT NULL,
  data    TEXT NOT NULL,
  mail    TEXT CHECK (mail IN ('owed','sent')),
  mail_to TEXT,
  at      REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS task (
  id         TEXT PRIMARY KEY,
  session_id TEXT NOT NULL,
  title      TEXT NOT NULL,
  spec_ref   TEXT NOT NULL,
  item_id    TEXT,
  owner_addr TEXT NOT NULL,                -- who hears about the end
  state      TEXT NOT NULL CHECK (state IN ('ready','running','done','failed'))
);

CREATE TABLE IF NOT EXISTS dispatch (
  id       TEXT PRIMARY KEY,
  task_id  TEXT NOT NULL,
  attempt  INTEGER NOT NULL,
  worker   TEXT NOT NULL,
  run_id   TEXT,
  state    TEXT NOT NULL CHECK (state IN ('running','done','failed','replaced')),
  outcome  TEXT,
  at       REAL NOT NULL,
  ended_at REAL
);
CREATE UNIQUE INDEX IF NOT EXISTS one_live_dispatch ON dispatch (task_id) WHERE state = 'running';

-- Who is behind the words a worker was given: the order, and each thing added later. One row by a stranger is enough
-- for every payment of that work to ask the owner.
CREATE TABLE IF NOT EXISTS task_words (
  id       INTEGER PRIMARY KEY AUTOINCREMENT,
  task_id  TEXT NOT NULL,
  text_ref TEXT NOT NULL,
  trust    TEXT NOT NULL CHECK (trust IN ('owner','model','untrusted')),
  who      TEXT NOT NULL,
  at       REAL NOT NULL
);

-- A report that did not count, kept so that the screen can say why.
CREATE TABLE IF NOT EXISTS dispatch_refusal (
  id          INTEGER PRIMARY KEY AUTOINCREMENT,
  task_id     TEXT NOT NULL,
  dispatch_id TEXT NOT NULL,
  why         TEXT NOT NULL,
  at          REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS "trigger" (
  id         TEXT PRIMARY KEY,
  session_id TEXT NOT NULL,
  agent      TEXT NOT NULL,
  kind       TEXT NOT NULL CHECK (kind IN ('timer','event','once','heartbeat')),
  title      TEXT NOT NULL,
  spec_json  TEXT NOT NULL,
  item_id    TEXT,
  next_at    REAL,
  state      TEXT NOT NULL DEFAULT 'on' CHECK (state IN ('on','spent','off'))
);

CREATE TABLE IF NOT EXISTS trigger_firing (
  id         INTEGER PRIMARY KEY AUTOINCREMENT,
  trigger_id TEXT NOT NULL,
  event_key  TEXT,                         -- the event's own id: the same event wakes once
  outcome    TEXT NOT NULL CHECK (outcome IN ('woke','quiet','duplicate','no_match')),
  note       TEXT NOT NULL,
  at         REAL NOT NULL
);
CREATE UNIQUE INDEX IF NOT EXISTS one_wake_per_event ON trigger_firing (trigger_id, event_key)
  WHERE outcome = 'woke' AND event_key IS NOT NULL;

-- One fact with where it came from. A new value never overwrites an old one.
CREATE TABLE IF NOT EXISTS memory (
  id            TEXT PRIMARY KEY,
  session_id    TEXT NOT NULL,
  scope         TEXT NOT NULL,
  key           TEXT NOT NULL,
  value         TEXT NOT NULL,
  source        TEXT NOT NULL,             -- the sentence it came from
  source_event  INTEGER,
  trust         TEXT NOT NULL CHECK (trust IN ('owner','tool','model','untrusted')),
  derived_from  TEXT NOT NULL DEFAULT '[]',
  valid_from    REAL NOT NULL,
  expires_at    REAL,
  superseded_by TEXT,
  state         TEXT NOT NULL CHECK (state IN ('active','superseded','disputed','quarantined','forgotten')),
  decided_by    TEXT NOT NULL              -- the rule that gave it this state, in words
);

CREATE TABLE IF NOT EXISTS memory_recall (
  id            INTEGER PRIMARY KEY AUTOINCREMENT,
  session_id    TEXT NOT NULL,
  run_id        TEXT,
  step          INTEGER,
  query         TEXT NOT NULL,
  hits_json     TEXT NOT NULL,
  rejected_json TEXT NOT NULL,
  at            REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS tidy_up (
  id          TEXT PRIMARY KEY,
  chat_id     TEXT NOT NULL,
  base_ref    TEXT NOT NULL,               -- MEMORY.md as it was when the draft was asked for
  draft_json  TEXT NOT NULL,
  checks_json TEXT NOT NULL,
  state       TEXT NOT NULL CHECK (state IN ('draft','applied','refused')),
  why         TEXT NOT NULL,
  at          REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS failure_cluster (
  id            TEXT PRIMARY KEY,
  title         TEXT NOT NULL,
  rule          TEXT NOT NULL,
  severity      TEXT NOT NULL CHECK (severity IN ('money','wrong','waste')),
  examples_json TEXT NOT NULL
);

-- A frozen case. The trigger below holds "frozen": its row cannot change.
CREATE TABLE IF NOT EXISTS eval_case (
  id            TEXT PRIMARY KEY,
  title         TEXT NOT NULL,
  cluster_id    TEXT,
  from_run      TEXT,
  from_event    INTEGER,
  input_ref     TEXT NOT NULL,             -- the exact input, as a blob
  expect_json   TEXT NOT NULL,
  split         TEXT NOT NULL CHECK (split IN ('tune','held_out')),
  must_not_fail INTEGER NOT NULL DEFAULT 0,
  frozen_at     REAL NOT NULL
);
CREATE TRIGGER IF NOT EXISTS eval_case_is_frozen BEFORE UPDATE ON eval_case
BEGIN SELECT RAISE(ABORT, 'an eval case is frozen'); END;

-- `config` itself is the engine's table: it reads a version, we write new ones. Here is how much of the work each gets.
CREATE TABLE IF NOT EXISTS config_share (
  version        TEXT PRIMARY KEY,
  share          REAL NOT NULL DEFAULT 0,
  from_candidate TEXT
);

CREATE TABLE IF NOT EXISTS candidate (
  id          TEXT PRIMARY KEY,
  title       TEXT NOT NULL,
  cluster_id  TEXT,
  base        TEXT NOT NULL,
  version     TEXT NOT NULL,
  level       TEXT NOT NULL,
  diff_json   TEXT NOT NULL,
  predicts    TEXT NOT NULL,
  state       TEXT NOT NULL,
  report_ref  TEXT
);

-- One call of the gate: one case, one version, one trial. Not a run, but it can be opened like one.
CREATE TABLE IF NOT EXISTS eval_try (
  candidate_id TEXT NOT NULL,
  round        INTEGER NOT NULL,           -- 1 = the first time this candidate was judged
  case_id      TEXT NOT NULL,
  version      TEXT NOT NULL,
  trial        INTEGER NOT NULL,
  request_ref  TEXT NOT NULL,              -- the exact bytes, with the seed and the noise in them
  reply_ref    TEXT NOT NULL,
  tok_input    INTEGER NOT NULL,
  tok_output   INTEGER NOT NULL,
  cost         REAL NOT NULL,
  passed       INTEGER NOT NULL,
  note         TEXT NOT NULL,
  PRIMARY KEY (candidate_id, round, case_id, version, trial)
);

CREATE TABLE IF NOT EXISTS rollout (
  id              INTEGER PRIMARY KEY AUTOINCREMENT,
  action          TEXT NOT NULL CHECK (action IN ('canary','live','rollback')),
  from_version    TEXT NOT NULL,
  to_version      TEXT NOT NULL,
  why             TEXT NOT NULL,
  not_undone_json TEXT NOT NULL DEFAULT '[]',
  at              REAL NOT NULL
);

-- A skill the bot wrote. The owner's own stand in lab/skills/shelf.md.
CREATE TABLE IF NOT EXISTS skill (
  id         TEXT PRIMARY KEY,
  session_id TEXT NOT NULL,
  name       TEXT NOT NULL,
  line       TEXT NOT NULL,                -- the only part that every prompt pays for
  text_ref   TEXT NOT NULL,
  by_run     TEXT NOT NULL,
  state      TEXT NOT NULL CHECK (state IN ('on_shelf','refused')),
  report_ref TEXT NOT NULL,                -- what the gate said about it
  at         REAL NOT NULL
);

-- What a helper sent, as it sent it. Which lines hold is worked out from its journal, and not stored.
CREATE TABLE IF NOT EXISTS digest (
  run_id     TEXT PRIMARY KEY,
  session_id TEXT NOT NULL,
  lines_json TEXT NOT NULL
);

-- A job that is longer than one session. What a new session must know stands here, and not in an old chat.
CREATE TABLE IF NOT EXISTS job (
  id           TEXT PRIMARY KEY,
  session_id   TEXT NOT NULL,
  goal         TEXT NOT NULL,
  contract_ref TEXT,                       -- what done means, written before the work
  state        TEXT NOT NULL CHECK (state IN ('planning','working','checking','done','needs_you')),
  run_id       TEXT NOT NULL,              -- the session that is at it now
  sessions     INTEGER NOT NULL DEFAULT 0,
  rounds       INTEGER NOT NULL DEFAULT 0  -- how often the checker sent it back
);
CREATE TABLE IF NOT EXISTS job_item (
  job_id TEXT NOT NULL,
  no     INTEGER NOT NULL,
  what   TEXT NOT NULL,
  state  TEXT NOT NULL CHECK (state IN ('open','done','open again')),
  why    TEXT NOT NULL DEFAULT '',         -- what the checker found
  by_run TEXT,
  PRIMARY KEY (job_id, no)
);
CREATE TABLE IF NOT EXISTS job_note (
  id     INTEGER PRIMARY KEY AUTOINCREMENT,
  job_id TEXT NOT NULL,
  run_id TEXT NOT NULL,
  text   TEXT NOT NULL,
  at     REAL NOT NULL
);
