-- Monitoring tick: everything except the status counters, in one round trip.
-- Called from: services/monitoring.py -> fetch_snapshot() (combined reader)
-- Rows are (kind, name, value), all text:
--   v = global variable, m = innodb_metrics counter, l = lock-wait summary.
-- SHOW GLOBAL STATUS stays a separate statement: performance_schema.global_status
-- has no Com_* counters (design.md, remote-connection-speed, section 3).
-- Needs SELECT on performance_schema and sys (the same as the Locks tab).
-- {variables} is replaced by a fixed list of names from the code, never user text.
SELECT 'v' AS kind, VARIABLE_NAME AS name, VARIABLE_VALUE AS value
  FROM performance_schema.global_variables
 WHERE VARIABLE_NAME IN ({variables})
UNION ALL
SELECT 'm', NAME, CAST(`COUNT` AS CHAR)
  FROM information_schema.innodb_metrics
 WHERE NAME = 'trx_rseg_history_len'
UNION ALL
SELECT 'l', 'waits', CAST(COUNT(*) AS CHAR)
  FROM sys.innodb_lock_waits
UNION ALL
SELECT 'l', 'longest', CAST(IFNULL(MAX(wait_age_secs), 0) AS CHAR)
  FROM sys.innodb_lock_waits
