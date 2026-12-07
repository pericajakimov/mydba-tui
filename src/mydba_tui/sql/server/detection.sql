-- Server detection at connect, in one round trip.
-- Called from: server/detection.py -> detect()
-- Rows are (k, v): the global variables that identify the server, the session
-- facts, the number of configured replica channels (a replica), and the hosts
-- of attached replicas from their binlog dump threads (a primary).
-- performance_schema.threads gives PROCESSLIST_HOST without the port.
-- Needs SELECT on performance_schema; without it detect() falls back to
-- separate statements.
SELECT VARIABLE_NAME AS k, VARIABLE_VALUE AS v
  FROM performance_schema.global_variables
 WHERE VARIABLE_NAME IN ('aurora_version', 'aurora_server_id', 'innodb_version',
                         'wsrep_cluster_name', 'wsrep_node_name', 'innodb_read_only',
                         'lower_case_table_names')
UNION ALL SELECT 'version', @@version
UNION ALL SELECT 'version_comment', @@version_comment
UNION ALL SELECT 'hostname', @@hostname
UNION ALL SELECT 'port', @@port
UNION ALL SELECT 'current_user', CURRENT_USER()
UNION ALL SELECT 'database', DATABASE()
UNION ALL SELECT 'connection_id', CONNECTION_ID()
UNION ALL SELECT 'replica_channels', COUNT(*)
  FROM performance_schema.replication_connection_configuration
UNION ALL SELECT 'replica_hosts',
       GROUP_CONCAT(DISTINCT PROCESSLIST_HOST ORDER BY PROCESSLIST_HOST SEPARATOR ',')
  FROM performance_schema.threads
 WHERE PROCESSLIST_COMMAND LIKE 'Binlog Dump%'
