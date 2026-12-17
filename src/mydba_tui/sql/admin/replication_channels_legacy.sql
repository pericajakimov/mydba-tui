-- Connection and applier state of every replica channel, for servers without
-- the MySQL 8.0 columns (MySQL 5.7, MariaDB).
-- Called from: services/replication.py -> fetch_replication()
--
-- Same columns, in the same order, as replication_channels.sql. The columns
-- tls_version, compression_algorithm and gtid_only, and the last queued
-- transaction (8.0 columns of replication_connection_status) are NULL
-- because such a server has none of them. Run only after
-- replication_channels.sql failed with errno 1054 or 1146.
SELECT c.channel_name,
       c.host,
       c.port,
       c.user,
       c.auto_position,
       c.ssl_allowed,
       c.ssl_cipher,
       NULL AS tls_version,
       c.connection_retry_interval,
       c.connection_retry_count,
       c.heartbeat_interval,
       NULL AS compression_algorithm,
       NULL AS gtid_only,
       s.source_uuid,
       s.service_state,
       s.count_received_heartbeats,
       s.last_heartbeat_timestamp,
       NULL AS last_queued_transaction,
       NULL AS last_queued_original_commit,
       NULL AS last_queued_immediate_commit,
       NULL AS last_queued_end_queue,
       NULL AS queueing_transaction,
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
