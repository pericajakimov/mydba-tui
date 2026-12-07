-- InnoDB Status counters in one round trip: history list length, deadlocks
-- since startup, and the active transaction summary.
-- Called from: services/innodb_status.py -> fetch_innodb_status()
-- SHOW ENGINE INNODB STATUS stays a separate statement (a SHOW cannot be part of
-- a SELECT). Needs the PROCESS privilege (innodb_trx, innodb_metrics); without it
-- the service falls back to one statement per part, so each part keeps its own
-- error message.
SELECT
    (SELECT m.`COUNT` FROM information_schema.innodb_metrics m
      WHERE m.NAME = 'trx_rseg_history_len') AS hll_count,
    (SELECT d.`COUNT` FROM information_schema.innodb_metrics d
      WHERE d.NAME = 'lock_deadlocks') AS deadlock_count,
    COUNT(*) AS total,
    COALESCE(SUM(t.trx_state = 'LOCK WAIT'), 0) AS lock_wait,
    TIMESTAMPDIFF(SECOND, MIN(t.trx_started), NOW()) AS oldest_age_seconds,
    (
        SELECT o.trx_mysql_thread_id
        FROM information_schema.innodb_trx o
        ORDER BY o.trx_started ASC
        LIMIT 1
    ) AS oldest_conn_id
FROM
    information_schema.innodb_trx t
