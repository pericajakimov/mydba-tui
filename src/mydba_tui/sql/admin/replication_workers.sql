-- Applier workers of every replica channel, one row per worker.
-- Called from: services/replication.py -> fetch_replication()
--
-- Workers with an error come first, then the busy ones, so the limit never cuts
-- the rows that matter. The reader keeps at most 8 per channel for the page and
-- counts all of them. Read-only. Read by position, in this order:
--   0 channel_name, 1 worker_id, 2 service_state, 3 last_error_number,
--   4 last_error_message, 5 last_error_timestamp, 6 last_applied_transaction,
--   7 last applied original commit, 8 last applied immediate commit,
--   9 last applied start apply, 10 last applied end apply,
--   11 applying_transaction, 12 applying start apply
SELECT channel_name,
       worker_id,
       service_state,
       last_error_number,
       last_error_message,
       last_error_timestamp,
       last_applied_transaction,
       last_applied_transaction_original_commit_timestamp,
       last_applied_transaction_immediate_commit_timestamp,
       last_applied_transaction_start_apply_timestamp,
       last_applied_transaction_end_apply_timestamp,
       applying_transaction,
       applying_transaction_start_apply_timestamp
  FROM performance_schema.replication_applier_status_by_worker
 ORDER BY channel_name,
          (last_error_number <> 0) DESC,
          (applying_transaction <> '') DESC,
          worker_id
 LIMIT 256
