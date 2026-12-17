-- Replication filters set on the replica channels.
-- Called from: services/replication.py -> fetch_replication()
--
-- Sent only when a Replicate_* column of SHOW REPLICA STATUS is not empty, so a
-- replica without filters pays nothing. Read-only. Read by position:
--   0 channel_name, 1 filter_name, 2 filter_rule, 3 configured_by,
--   4 active_since, 5 counter
SELECT channel_name,
       filter_name,
       filter_rule,
       configured_by,
       active_since,
       counter
  FROM performance_schema.replication_applier_filters
 ORDER BY channel_name, filter_name
