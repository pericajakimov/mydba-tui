-- Summary of active InnoDB transactions: count, lock waits, and the oldest one.
-- Called from: services/innodb_status.py -> fetch_innodb_status()
-- One aggregate row; oldest_age_seconds and oldest_conn_id are NULL when there
-- are no transactions.
SELECT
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
