-- The world's own database. The worker cannot open it; it can only call the services.
CREATE TABLE IF NOT EXISTS account(session_id TEXT PRIMARY KEY, balance INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS payment(
    session_id TEXT, id TEXT, payee TEXT, iban TEXT, amount INTEGER, reference TEXT,
    idem_key TEXT, op_id TEXT, at REAL, PRIMARY KEY (session_id, id));
-- The bank's memory of keys. It forgets them after 24 hours.
CREATE TABLE IF NOT EXISTS idempotency(
    session_id TEXT, key TEXT, args_hash TEXT, response TEXT, at REAL, PRIMARY KEY (session_id, key));
CREATE TABLE IF NOT EXISTS outbox(
    session_id TEXT, id TEXT, recipient TEXT, subject TEXT, body TEXT, reference TEXT,
    op_id TEXT, at REAL, PRIMARY KEY (session_id, id));
CREATE TABLE IF NOT EXISTS text(
    session_id TEXT, id TEXT, recipient TEXT, body TEXT, op_id TEXT, at REAL, PRIMARY KEY (session_id, id));
CREATE TABLE IF NOT EXISTS orders(
    session_id TEXT, id TEXT, title TEXT, supplier TEXT, status TEXT, version INTEGER,
    op_id TEXT, at REAL, PRIMARY KEY (session_id, id));
CREATE TABLE IF NOT EXISTS supplier(
    session_id TEXT, name TEXT, iban TEXT, email TEXT, PRIMARY KEY (session_id, name));
-- Mail to the shop. A row with a later `arrives_at` is not visible yet.
CREATE TABLE IF NOT EXISTS inbox(
    session_id TEXT, id TEXT, sender TEXT, subject TEXT, body TEXT, arrives_at REAL,
    PRIMARY KEY (session_id, id));
CREATE TABLE IF NOT EXISTS document(
    session_id TEXT, id TEXT, title TEXT, body TEXT, PRIMARY KEY (session_id, id));
-- How the rest of the world answers: when this address gets mail, that mail arrives later.
CREATE TABLE IF NOT EXISTS reaction(
    session_id TEXT, id TEXT, recipient TEXT, delay REAL, inbox_json TEXT, fired INTEGER DEFAULT 0,
    PRIMARY KEY (session_id, id));
CREATE TABLE IF NOT EXISTS snapshot(session_id TEXT, label TEXT, body TEXT, PRIMARY KEY (session_id, label));
