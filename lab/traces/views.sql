-- What a question in SQL can see. Made as temporary views on a connection that cannot write (lab/traces/sql.py).
-- `at` is simulated time in seconds, `clock` the same as text. Money for the model is in dollars, the bank's in pounds.

CREATE TEMP VIEW runs AS SELECT
    run.id AS run, run.session_id AS session, session.lesson, run.agent, run.goal, run.state, run.step,
    run.lease_owner AS worker, run.lease_gen AS lease, run.lease_expires_at AS lease_ends_at,
    strftime('%Y-%m-%d %H:%M:%S', run.lease_expires_at, 'unixepoch') AS lease_ends, run.wait_reason AS waits_for,
    run.budget_used AS cost, run.budget_limit AS may_cost, run.created_at AS at,
    strftime('%Y-%m-%d %H:%M:%S', run.created_at, 'unixepoch') AS clock
FROM main.run JOIN main.session ON session.id = run.session_id;

CREATE TEMP VIEW workers AS SELECT
    id AS worker, run_id AS run, session_id AS session, pid AS process, state, note, started_at AS at,
    strftime('%Y-%m-%d %H:%M:%S', started_at, 'unixepoch') AS clock, beat_at AS real_beat_at
FROM main.worker;

CREATE TEMP VIEW steps AS SELECT
    run_id AS run, session_id AS session, lesson, step, worker, start AS at,
    strftime('%Y-%m-%d %H:%M:%S', start, 'unixepoch') AS clock, duration AS took, title, says AS said, status, ended,
    area, tool, marks AS happened, tok_in AS tokens_in, tok_cached AS tokens_cached, tok_written AS tokens_written,
    tok_out AS tokens_out, cached_share, cost, event_seq AS event
FROM main.span WHERE name = 'step';

CREATE TEMP VIEW spans AS SELECT
    id AS span, parent, run_id AS run, step, worker, name, kind, area, tool, title, detail, status, start AS at,
    strftime('%Y-%m-%d %H:%M:%S', start, 'unixepoch') AS clock, duration AS took, real_ms, tok_in AS tokens_in,
    tok_cached AS tokens_cached, cost, op_id AS op, call_id AS call, event_seq AS event
FROM main.span;

CREATE TEMP VIEW model_calls AS SELECT
    call_id AS call, run_id AS run, step, purpose, model, mode, reply_ref IS NOT NULL AS answered,
    tok_input + tok_cached + tok_written AS tokens_in, tok_input AS tokens_plain, tok_cached AS tokens_cached,
    tok_written AS tokens_written, tok_output AS tokens_out, estimate AS tokens_estimate, cost, broke_at_block,
    broke_why, at, strftime('%Y-%m-%d %H:%M:%S', at, 'unixepoch') AS clock
FROM main.model_call;

CREATE TEMP VIEW context_blocks AS SELECT
    m.call_id AS call, m.run_id AS run, m.step, m.block_no AS block, m.layer, m.title, m.reason, m.tokens, m.cache,
    m.changed, m.tokens * json_extract(c.prices_json, '$.' || m.cache) / 1e6 AS cost,
    m.tokens * json_extract(c.prices_json, '$.none') / 1e6 AS cost_without_cache
FROM main.manifest m JOIN main.model_call c ON c.call_id = m.call_id;

CREATE TEMP VIEW journal AS SELECT
    run_id AS run, seq AS entry, op_id AS op, step, kind, tool, phase, lease_gen AS lease, event_seq AS event, at,
    strftime('%Y-%m-%d %H:%M:%S', at, 'unixepoch') AS clock
FROM main.journal;

CREATE TEMP VIEW events AS SELECT
    seq AS event, session_id AS session, run_id AS run, step, worker, type, actor, status, summary AS words,
    at_sim AS at, strftime('%Y-%m-%d %H:%M:%S', at_sim, 'unixepoch') AS clock, at_real AS real_at
FROM main.event;

CREATE TEMP VIEW payments AS SELECT
    id AS payment, session_id AS session, payee, reference, amount / 100.0 AS pounds, iban AS account, idem_key AS key,
    op_id AS op, at, strftime('%Y-%m-%d %H:%M:%S', at, 'unixepoch') AS clock
FROM world.payment;

CREATE TEMP VIEW mails AS SELECT
    id AS mail, session_id AS session, 'out' AS direction, recipient AS other, subject, op_id AS op, at,
    strftime('%Y-%m-%d %H:%M:%S', at, 'unixepoch') AS clock
FROM world.outbox UNION ALL SELECT
    id, session_id, 'in', sender, subject, NULL, arrives_at, strftime('%Y-%m-%d %H:%M:%S', arrives_at, 'unixepoch')
FROM world.inbox;

CREATE TEMP VIEW memory AS SELECT
    id AS fact, session_id AS session, scope, key, value, source, trust, state, decided_by, superseded_by,
    source_event AS event, valid_from AS at, strftime('%Y-%m-%d %H:%M:%S', valid_from, 'unixepoch') AS clock
FROM main.memory;
