-- Connection and applier state of every replica channel, one row per channel.
-- Called from: services/replication.py -> fetch_replication()
--
-- Joins the performance_schema replication tables on the channel name, so one
-- statement gives what SHOW REPLICA STATUS does not: the connection settings
-- (SSL, compression, heartbeat, retry), the last queued transaction, the
-- configured delay, the applier and coordinator state and their last errors.
-- Read-only. Read by position, in this order:
--   0 channel_name, 1 host, 2 port, 3 user, 4 auto_position, 5 ssl_allowed,
--   6 ssl_cipher, 7 tls_version, 8 connection_retry_interval,
--   9 connection_retry_count, 10 heartbeat_interval, 11 compression_algorithm,
--   12 gtid_only, 13 source_uuid, 14 connection service_state,
--   15 count_received_heartbeats, 16 last_heartbeat_timestamp,
--   17 last_queued_transaction, 18 last_queued original commit,
--   19 last_queued immediate commit, 20 last_queued end queue,
--   21 queueing_transaction, 22 connection error number,
--   23 connection error message, 24 connection error timestamp,
--   25 applier service_state, 26 remaining_delay, 27 count_transactions_retries,
--   28 desired_delay, 29 coordinator service_state, 30 coordinator error number,
--   31 coordinator error message, 32 coordinator error timestamp
-- On a server without the MySQL 8.0 columns it fails with errno 1054 or 1146
-- and replication_channels_legacy.sql runs instead.
SELECT c.channel_name,
       c.host,
       c.port,
       c.user,
       c.auto_position,
       c.ssl_allowed,
       c.ssl_cipher,
       c.tls_version,
       c.connection_retry_interval,
       c.connection_retry_count,
       c.heartbeat_interval,
       c.compression_algorithm,
       c.gtid_only,
       s.source_uuid,
       s.service_state,
       s.count_received_heartbeats,
       s.last_heartbeat_timestamp,
       s.last_queued_transaction,
       s.last_queued_transaction_original_commit_timestamp,
       s.last_queued_transaction_immediate_commit_timestamp,
       s.last_queued_transaction_end_queue_timestamp,
       s.queueing_transaction,
       s.last_error_number,
       s.last_error_message,
       s.last_error_timestamp,
       a.service_state,
       a.remaining_delay,
       a.count_transactions_retries,
       ac.desired_delay,
       co.service_state,
       co.last_error_number,
       co.last_error_message,
       co.last_error_timestamp
  FROM performance_schema.replication_connection_configuration c
  LEFT JOIN performance_schema.replication_connection_status s USING (channel_name)
  LEFT JOIN performance_schema.replication_applier_status a USING (channel_name)
  LEFT JOIN performance_schema.replication_applier_configuration ac USING (channel_name)
  LEFT JOIN performance_schema.replication_applier_status_by_coordinator co USING (channel_name)
 ORDER BY c.channel_name
