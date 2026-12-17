-- Connections that read this server's binary log (dump threads).
-- Called from: services/replication_clients.py -> fetch_clients()
--
-- Replicas, mysqlbinlog --read-from-remote-server, Debezium and other CDC tools
-- all show as a "Binlog Dump" thread: "Binlog Dump" is position based and
-- "Binlog Dump GTID" is GTID based. performance_schema.threads has the host
-- without the port and exists on MySQL 5.7 too (the processlist table of
-- performance_schema is 8.0.22 and later). Read-only. Read by position:
--   0 processlist_id, 1 thread_id, 2 processlist_user, 3 processlist_host,
--   4 processlist_command, 5 processlist_time, 6 processlist_state,
--   7 connection_type
SELECT t.processlist_id,
       t.thread_id,
       t.processlist_user,
       t.processlist_host,
       t.processlist_command,
       t.processlist_time,
       t.processlist_state,
       t.connection_type
  FROM performance_schema.threads t
 WHERE t.processlist_command LIKE 'Binlog%'
 ORDER BY t.processlist_host, t.processlist_user, t.processlist_id
