-- Connection facts of the binary log clients: compression, encryption, bytes sent.
-- Called from: services/replication_clients.py -> fetch_clients()
--
-- Sent only when replication_clients.sql returned rows. {thread_ids} is replaced
-- by the thread ids of those rows, each converted with int() first, so nothing
-- else is put into the text. status_by_thread holds a row per thread and per
-- variable, so it is never read for all connections. Ssl_version is empty for a
-- connection that is not encrypted. Read-only. Read by position:
--   0 thread_id, 1 variable_name, 2 variable_value
SELECT thread_id,
       variable_name,
       variable_value
  FROM performance_schema.status_by_thread
 WHERE thread_id IN ({thread_ids})
   AND variable_name IN ('Compression', 'Compression_algorithm', 'Ssl_version',
                         'Ssl_cipher', 'Bytes_sent')
