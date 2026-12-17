# Replication Channels Design

Status: **Done 2026-12-16** (built, tested and confirmed by the user in the real app; approved 2026-12-16).
Requirements: `.kiro/specs/replication-channels/requirements.md` (approved 2026-12-16).

## 1. Summary

The Administration Replication tab becomes the only place for replication. One load reads
the channels (status, connection, applier, workers), the binary log state, the clients that
read the binary log, GTID state and the Galera state, on a worker over the Monitoring
connection, as today. A pure page builder turns the result into the page (markup for the
screen, plain text for the copy). The Monitoring Replication sub-tab and the sampler's
replication read are removed.

| Part | Where | What |
|---|---|---|
| Statements | `src/mydba_tui/sql/admin/replication_*.sql` (new, five files) | Connection and applier per channel, workers, filters, clients, client status |
| Reader | `services/replication.py` (extended) | Runs the statements, returns plain data; legacy column names; per-connection fallbacks |
| Clients | `services/replication_clients.py` (new) | The client rows, the match with `SHOW REPLICAS` |
| Findings | `services/replication_findings.py` (new) | Pure: `ReplicationInfo` to findings and to the verdict |
| Page builder | `ui/replication_page.py` (new) | Pure: info to markup and to copy text (summary, findings, blocks, GTID) |
| Shared page helper | `ui/info_page.py` (new) | `_Page` and `Styled` moved out of `ui/schema_view.py` (section 8.1) |
| Chart | `renderers/chart.py` | `render_multi_timeseries` (several lines, markup output) |
| Formats | `utils/format.py` | `format_age`, `format_rate` next to `format_bytes` |
| View | `ui/screens/administration.py` | `ReplicationView` keeps the life cycle only (load, live, history, draw) |
| Help | `help/administration/replication.md` (rewritten); `help/monitoring/replication.md` deleted | |

`administration.py` is about 3000 lines, so everything new is in new modules and the view only
holds the widget code.

## 2. Findings that shaped the design

Checked on 2026-12-16 on a local MySQL 8.4.10, read-only `SELECT`s and `SHOW`s; the server has
no replica channel and no binlog client, so a real channel row and a real streaming row were
**not** seen (see section 14).

1. **The replication tables of `performance_schema` exist with these columns** (8.4):
   `replication_connection_configuration` (host, port, user, `AUTO_POSITION`, `SSL_ALLOWED`,
   `SSL_CIPHER`, `TLS_VERSION`, `CONNECTION_RETRY_INTERVAL`, `CONNECTION_RETRY_COUNT`,
   `HEARTBEAT_INTERVAL`, `COMPRESSION_ALGORITHM`, `GTID_ONLY`),
   `replication_connection_status` (`SOURCE_UUID`, `SERVICE_STATE`, `COUNT_RECEIVED_HEARTBEATS`,
   `LAST_HEARTBEAT_TIMESTAMP`, `LAST_QUEUED_TRANSACTION` and its timestamps, last error with
   timestamp), `replication_applier_status` (`SERVICE_STATE`, `REMAINING_DELAY`,
   `COUNT_TRANSACTIONS_RETRIES`), `replication_applier_configuration` (`DESIRED_DELAY`),
   `replication_applier_status_by_coordinator` (state, last error, processing transaction),
   `replication_applier_status_by_worker` (per worker: state, last error with timestamp,
   `LAST_APPLIED_TRANSACTION` with original commit, immediate commit, start apply and end
   apply timestamps, `APPLYING_TRANSACTION` with timestamps) and
   `replication_applier_filters` (`FILTER_NAME`, `FILTER_RULE`, `CONFIGURED_BY`,
   `ACTIVE_SINCE`, `COUNTER`). Column names differ on 5.7 and MariaDB (best effort, section 5).
2. **All of them are keyed by `CHANNEL_NAME`**, so connection, applier configuration, applier
   state and coordinator join into **one row per channel** in one statement. The workers are
   many rows per channel and are a second statement; they replace the existing busy-workers
   statement (`_busy_workers_by_channel`), so the statement count does not grow.
3. **`performance_schema.threads` has what the client list needs**: `PROCESSLIST_ID`, `_USER`,
   `_HOST` (without the port), `_COMMAND`, `_TIME`, `_STATE`, `CONNECTION_TYPE`. It exists on
   5.7 too (the `performance_schema.processlist` table is 8.0.22 and later).
4. **`performance_schema.status_by_thread` has the per-connection** `Compression` (`ON`/`OFF`),
   `Compression_algorithm`, `Ssl_version`, `Ssl_cipher`, `Bytes_sent`, `Bytes_received`. For an
   ordinary connection it returned `Compression = OFF` and empty `Ssl_version`/algorithm. The
   user confirmed on a real server that `Ssl_version` is `TLSv1.3` or empty; encryption is read
   from it, not from `CONNECTION_TYPE`. A table that holds a row per thread and per variable
   must not be scanned for all connections, so the status is read for the dump threads only
   (section 3.4).
5. **The existing reader reads only the new column names** (`Replica_IO_Running`,
   `Source_Host` ...), through `_get`. A server that answers `SHOW SLAVE STATUS` with the old
   names (`Slave_IO_Running`, `Master_Host`) would show no channel. The design adds a name map
   (section 5.2). This is a fault found in the current code, fixed here because the new
   reader touches every column anyway.
6. **The Monitoring Replication sub-tab already has the draw-at-full-size pattern**
   (`on_resize`, skip while the width is 0, `log_graph_draw`). The Administration view does
   not: `_render_view` draws with `max(self.size.width - 4, 20)` at once. That is the fault
   the user saw (section 10.3). `InnoDbStatusView` has the same code shape (`_render_hll_chart`
   in its `_render_view`); it is checked in task 9 and fixed the same way.
7. **Colours.** `render_timeseries` returns a Rich `Text` with fixed colour names
   (`cyan`). Rich styles do not know theme variables. A `Static` given a markup string does
   (`[bold $text-accent]`, verified for the schema page). The multi-line chart therefore
   returns markup (braille characters have no markup meaning), not a `Text`.
8. **Time and size helpers.** `format_bytes` (`utils/format.py`) is the byte formatter of the
   schema page; `administration._format_bytes` is an older copy. `copy_docs.format_seconds`
   writes `3h 16m 0s`, not the form asked for (`12m 05s`, `3h 20m`), and is used by other views
   (not changed).
9. **The Monitoring tick reads the replica status only on a server with channels**
   (`_reads_replication`). Removing it saves one statement per tick on a replica and nothing on
   other servers.

## 3. The statements

All statements are plain `SELECT`s (and the existing `SHOW`s), tagged with `tag_sql`, logged
with `log_sql`, read by position, no placeholders, one statement at a time (no multi-statement
mode). Source names `administration.replication.*`. A failed optional read hides only its own
part (`_rows_as_dicts`: an access or missing-table error gives no rows and is logged; a lost
connection is raised).

| # | Statement | When | Rows |
|---|---|---|---|
| 1 | `SHOW GLOBAL VARIABLES WHERE ...` (existing) | always | about 10 |
| 2 | `SHOW REPLICA STATUS` / `SLAVE` (existing, required) | always | one per channel |
| 3 | `admin/replication_channels.sql` | at least one channel | one per channel |
| 4 | `admin/replication_workers.sql` | at least one channel | at most 256 |
| 5 | `admin/replication_filters.sql` | a `Replicate_*` column of a channel is not empty | few |
| 6 | `SHOW BINARY LOG STATUS` / `MASTER STATUS` (existing) | always | 0 or 1 |
| 7 | `SHOW BINARY LOGS` (existing) | always | number of binlogs |
| 8 | `admin/replication_clients.sql` | always | one per dump thread |
| 9 | `admin/replication_client_status.sql` | at least one client | at most 6 per client |
| 10 | `SHOW REPLICAS` / `SLAVE HOSTS` (existing) | at least one client | few |
| 11 | `SHOW GLOBAL STATUS WHERE ...` wsrep (existing) | Galera node only | 4 |

A typical replica with two channels and no client: statements 1 to 4, 6, 7, 8 = **7**
(before: 1, 2, busy workers, replicas, 6, 7 = 6). A primary with two replicas and one CDC tool:
1, 2, 6, 7, 8, 9, 10 = 7 (before: 1, 2, replicas, 6, 7 = 5). A standalone server: 1, 2, 6, 7, 8 = 5
(before 5: the old `SHOW REPLICAS` is replaced by statement 8). All on the worker, none on the
UI thread, none on the Monitoring tick.

### 3.1 `replication_channels.sql` (statement 3)

One row per channel. Columns, in order: `channel_name`, `host`, `port`, `user`, `auto_position`,
`ssl_allowed`, `ssl_cipher`, `tls_version`, `connect_retry_interval`, `connect_retry_count`,
`heartbeat_interval`, `compression_algorithm`, `gtid_only`, `source_uuid`, `conn_state`,
`received_heartbeats`, `last_heartbeat`, `last_queued_trx`, `last_queued_original_commit`,
`last_queued_immediate_commit`, `last_queued_end_queue`, `queueing_trx`, `conn_error_number`,
`conn_error_message`, `conn_error_timestamp`, `applier_state`, `remaining_delay`,
`trx_retries`, `desired_delay`, `coordinator_state`, `coordinator_error_number`,
`coordinator_error_message`, `coordinator_error_timestamp`.

```sql
SELECT c.channel_name, c.host, c.port, c.user, c.auto_position, c.ssl_allowed,
       c.ssl_cipher, c.tls_version, c.connection_retry_interval, c.connection_retry_count,
       c.heartbeat_interval, c.compression_algorithm, c.gtid_only,
       s.source_uuid, s.service_state, s.count_received_heartbeats, s.last_heartbeat_timestamp,
       s.last_queued_transaction, s.last_queued_transaction_original_commit_timestamp,
       s.last_queued_transaction_immediate_commit_timestamp,
       s.last_queued_transaction_end_queue_timestamp, s.queueing_transaction,
       s.last_error_number, s.last_error_message, s.last_error_timestamp,
       a.service_state, a.remaining_delay, a.count_transactions_retries, ac.desired_delay,
       co.service_state, co.last_error_number, co.last_error_message, co.last_error_timestamp
  FROM performance_schema.replication_connection_configuration c
  LEFT JOIN performance_schema.replication_connection_status s USING (channel_name)
  LEFT JOIN performance_schema.replication_applier_status a USING (channel_name)
  LEFT JOIN performance_schema.replication_applier_configuration ac USING (channel_name)
  LEFT JOIN performance_schema.replication_applier_status_by_coordinator co USING (channel_name)
 ORDER BY c.channel_name
```

The columns that are 8.0 or later (`gtid_only`, `compression_algorithm`, `tls_version`) make the
statement fail with errno 1054 on 5.7 and MariaDB. `replication_channels_legacy.sql` is the
same statement without them (`NULL` in their place), and runs when the first fails with 1054
or 1146 (section 5.3). On a server where `performance_schema` is off the tables are empty:
the channel blocks then show what `SHOW REPLICA STATUS` gave, without the extra rows.

### 3.2 `replication_workers.sql` (statement 4)

One row per applier worker, errors and busy workers first, so the limit never cuts the ones
that matter:

```sql
SELECT channel_name, worker_id, service_state, last_error_number, last_error_message,
       last_error_timestamp, last_applied_transaction,
       last_applied_transaction_original_commit_timestamp,
       last_applied_transaction_immediate_commit_timestamp,
       last_applied_transaction_start_apply_timestamp,
       last_applied_transaction_end_apply_timestamp, applying_transaction,
       applying_transaction_start_apply_timestamp
  FROM performance_schema.replication_applier_status_by_worker
 ORDER BY channel_name,
          (last_error_number <> 0) DESC, (applying_transaction <> '') DESC, worker_id
 LIMIT 256
```

The reader keeps at most **8 workers per channel** for the page: every worker with an error,
then the busy ones, then the first by id; the line "N more workers not listed" says what was
cut (the count of all workers and of busy workers is kept). The applying count replaces
`_busy_workers_by_channel`.

### 3.3 `replication_filters.sql` (statement 5)

`SELECT channel_name, filter_name, filter_rule, configured_by, active_since, counter FROM
performance_schema.replication_applier_filters ORDER BY channel_name, filter_name`. It is sent
only when a channel's `Replicate_*` columns (statement 2) show a filter, so a replica without
filters pays nothing. The page shows `filter_name`, the rule (cut at 120 characters on the
screen, whole in the copy), and who configured it. When the table is unreadable, the page shows
the `Replicate_*` values of the status row, which is the same information without the source.

### 3.4 `replication_clients.sql` and `replication_client_status.sql` (statements 8 and 9)

```sql
SELECT t.processlist_id, t.thread_id, t.processlist_user, t.processlist_host,
       t.processlist_command, t.processlist_time, t.processlist_state, t.connection_type
  FROM performance_schema.threads t
 WHERE t.processlist_command LIKE 'Binlog%'
 ORDER BY t.processlist_host, t.processlist_user, t.processlist_id
```

The user's idea, on `threads` instead of `performance_schema.processlist`: the same columns,
the host without the port, and it exists on 5.7. The command is `Binlog Dump` (position based) or
`Binlog Dump GTID`. Statement 9 runs only when statement 8 returned rows:

```sql
SELECT thread_id, variable_name, variable_value
  FROM performance_schema.status_by_thread
 WHERE thread_id IN (<thread ids>)
   AND variable_name IN ('Compression', 'Compression_algorithm', 'Ssl_version',
                         'Ssl_cipher', 'Bytes_sent')
```

The ids are integers the server returned in statement 8; the reader converts each with `int()`
before it builds the list (nothing else is put into the text). If statement 9 fails (5.7
without the table, access), the rows are shown without encryption, compression and bytes, and
the columns say "unknown", not "no" (a missing fact is never drawn as a negative).

## 4. Data model (`services/replication.py`)

`ReplicaChannel` keeps its fields and gets new ones **at the end with defaults**, so the
existing constructors and tests keep working:

| Group | Fields |
|---|---|
| Source | `source_uuid`, `source_server_id`, `source_user`, `heartbeat_interval`, `connect_retry`, `retry_count`, `ssl_allowed`, `ssl_cipher`, `tls_version`, `compression_algorithm`, `gtid_only` |
| Connection | `conn_state`, `received_heartbeats`, `last_heartbeat`, `last_queued: Transaction | None`, `queueing_trx` |
| Delay | `sql_delay`, `sql_remaining_delay` (from the status row; `desired_delay`/`remaining_delay` of statement 3 fill them when the status row lacks them) |
| Applier | `sql_running_state`, `applier_state`, `coordinator_state`, `workers: list[WorkerStatus]`, `workers_total`, `workers_busy` |
| Errors | `last_io_error_ts`, `last_sql_error_ts`, plus the connection and coordinator errors as `(number, message, timestamp)` |
| Filters | `filters: list[FilterRule]`, `replicate_columns: dict[str, str]` (only the non-empty ones of the status row) |

`WorkerStatus`: `worker_id`, `state`, `error_number`, `error_message`, `error_timestamp`,
`last_applied` (`Transaction`), `applying` (`Transaction`). `Transaction`: `gtid`,
`original_commit`, `immediate_commit`, `start`, `end` (all strings, empty when not set), with
`apply_seconds` derived (end minus start) for the page. `lag_ms`-style derived values are
computed in the page builder, not stored.

`PrimaryInfo.replicas: list[ReplicaRow]` is replaced by `ReplicationInfo.clients:
list[ReplicationClient]`. `PrimaryInfo` keeps the binlog fields (`is_primary` is now
`bool(info.clients)` on `ReplicationInfo`).

`ReplicationClient`: `connection_id`, `user`, `host`, `command`, `kind` (`"GTID"` or
`"position"`), `state`, `seconds_open`, `connection_type`, `encrypted: bool | None`,
`tls_version`, `cipher`, `compressed: bool | None`, `compression_algorithm`,
`bytes_sent: int | None`, `bytes_per_second: float | None`, `server_id`, `replica_uuid`
(`None` or empty for a client that is not a registered replica). `None` means "not known".

## 5. Reader changes (`services/replication.py`)

### 5.1 Flow of `fetch_replication(scope="all")`

1. Variables (statement 1), then channels (2) as today.
2. If there are channels: statements 3 and 4, merged into the channels by `channel_name`;
   statement 5 when a `Replicate_*` value is set.
3. Binary log state (6, 7) as today. The `SHOW REPLICAS` call moves out of `_fetch_primary`.
4. Clients (8, 9, 10) through `services/replication_clients.py`.
5. GTID from the variables, cluster as today.

`scope="channels"` (the Monitoring tick) is **removed** with the sub-tab; the argument and the
`variables` parameter of that caller go away. `fetch_replication` has one caller left.

### 5.2 Legacy column names

`_get(row, key)` gets a table `_LEGACY_NAMES` (`Replica_IO_Running` to `Slave_IO_Running`,
`Replica_SQL_Running` to `Slave_SQL_Running`, `Source_Host` to `Master_Host`, `Source_Port` to
`Master_Port`, `Source_Log_File` to `Master_Log_File`, `Read_Source_Log_Pos` to
`Read_Master_Log_Pos`, `Relay_Source_Log_File` to `Relay_Master_Log_File`, `Exec_Source_Log_Pos`
to `Exec_Master_Log_Pos`, `Seconds_Behind_Source` to `Seconds_Behind_Master`, `Source_UUID` to
`Master_UUID`, `Source_Server_Id` to `Master_Server_Id`, `Source_User` to `Master_User`,
`Replica_SQL_Running_State` to `Slave_SQL_Running_State`, `Source_Retry_Count` to
`Master_Retry_Count`, `Source_SSL_Allowed` to `Master_SSL_Allowed`, `Source_Bind` to
`Master_Bind`, `Source_Connect_Retry`/`Connect_Retry` as is). It looks for the new name first,
then the old one. No second statement and no guessing: the table is only a name lookup.
(`Source_Id` of `SHOW SLAVE HOSTS` is `Master_id`, `Replica_UUID` is `Slave_UUID`.)

### 5.3 Fallbacks, remembered per connection

A small `ReplicationFeatures` object (flags `legacy_channels`, `no_client_status`) is held by the
view, reset when the connection set changes (a new `ServerInfo`), as `schema-details` does with
its features. Statement 3 failing with errno 1054 or 1146 sets `legacy_channels`; if the legacy
form fails too, the channel blocks have no performance_schema detail and the page says so once
("Connection and applier detail is not available on this server"). Statement 9 failing sets
`no_client_status`, so the next load does not send it. A failure is logged once per connection.

## 6. Replication clients (`services/replication_clients.py`)

### 6.1 Reading

`kind` is `"GTID"` for `Binlog Dump GTID`, else `"position"`. `encrypted` is `True` when
`Ssl_version` is not empty (the cipher is kept), `False` when it is empty and the status was
read, `None` when the status was not read. `compressed` is `Compression = "ON"`; the algorithm
comes from `Compression_algorithm` (empty on a server that does not report it: shown as `yes`
without a name). `bytes_sent` is `int(Bytes_sent)`. A connection over a socket
(`CONNECTION_TYPE = "Socket"`) shows the host as `socket` and is never listed as a "remote"
client by the findings.

### 6.2 Bytes rate

The view keeps `_client_bytes: dict[int, tuple[float, int]]` (connection id to monotonic time
and bytes). After a load it computes `bytes_per_second = (new - old) / elapsed` for each id that
is in both loads and whose count did not go down; the others have `None` (shown as a dash).
The map is replaced by the new loads, so a client that left is forgotten. The first load
after opening the tab has no rate; with live updates on, the second has.

### 6.3 Match with `SHOW REPLICAS`
`SHOW REPLICAS` is read only when there is at least one client. Two rules, in this order; a
paired client gets `server_id` and `replica_uuid`:

1. **Host:** **exactly one** `SHOW REPLICAS` row and **exactly one** client have the same
   non-empty host (case-insensitive). Two replicas on one host, or the same host twice among
   the clients, pair nothing here.
2. **Leftover:** after the host pairs are removed, if **exactly one** client and **exactly
   one** row remain, they are paired. Every registered replica has its own dump thread, so the
   replicas are a subset of the clients: one client and one row left over must be the same
   server. This covers a replica with no `report_host` (empty `Host`) and a `report_host` that
   differs from the peer address. A client over a socket takes part only here.

With two or more leftover clients or rows nothing can tell which is which, so they stay
unpaired: a wrong mark is worse than none (requirement R6.4). The page shows the mark as
`MySQL replica` with the server id and UUID; an unmatched client shows a dim `-` (and `-` in
the copy). A `SHOW REPLICAS` row that matches no client is not shown separately (it has no
live connection to show).
## 7. Findings and verdict (`services/replication_findings.py`)

Pure functions of `ReplicationInfo`; the limits are module constants (no setting before the
settings editor, 0.11.0).

| Constant | Value | Source |
|---|---|---|
| `LAG_WARN_SECONDS` | 30 | existing |
| `BACKLOG_WARN_BYTES` | 512 MB | proposal (user has no numbers) |
| `RELAY_SPACE_WARN_BYTES` | 4 GB | proposal |
| `FINDINGS_PER_KIND` | 20 | as `schema-details` |

A finding is `(level, kind, channel_or_client, text)`; level is `error`, `warn` or `info`.
Order: errors, warnings, information; inside a level, by channel then kind.

- **Stopped thread.** IO thread not `Yes` (`Connecting` is told apart: "IO thread connecting"),
  or SQL thread not `Yes`: `error`, names the channel and the thread.
- **Error.** A last IO or SQL error, or a worker error: `error`, with errno and message, the
  worker id and the error time when a worker has it. A worker error is named before the
  channel's SQL error when both exist (the SQL error row is usually the summary of the worker's).
- **Lagging.** `seconds_behind >= LAG_WARN_SECONDS + sql_delay`: `warn`, "N s behind" (and
  "beyond its delay of D s" when there is a delay). A channel with a delay is therefore never
  flagged only because of the delay (a refinement of requirement R4, which says to leave a
  delayed channel out of the lagging finding: here only the excess over the delay counts).
- **Delayed.** `sql_delay > 0`: `info`, "delayed by D s, N s remaining" (`SQL_Remaining_Delay`).
- **Lag unknown.** Both threads run and `seconds_behind` is `NULL`: `warn`.
- **Backlog.** `unapplied_bytes >= BACKLOG_WARN_BYTES`: `warn`, with the size. **Relay log.**
  `relay_log_space >= RELAY_SPACE_WARN_BYTES`: `warn`.
- **Client not encrypted** (`encrypted is False`, host not `socket`, `localhost`, `127.0.0.1`,
  `::1`): `info`, "user@host reads the binary log without encryption". **Client not
  compressed** (`compressed is False`, same host test): `info`. A client whose encryption or
  compression is unknown (`None`) is never listed.

`compute_verdict` keeps its shape and counts all channels: the worst level decides.
`BROKEN`: "BROKEN — channel 'a': 1062 ..." and "(+N more broken)" when there are more.
`LAGGING`: names the worst channel and its lag. `HEALTHY`: "HEALTHY — 2 channels running,
worst lag 3s". A server with one channel gets the wording it has today. `PRIMARY`: "PRIMARY —
N replication clients" (R6.8). A delayed channel counts as healthy.

## 8. The page (`ui/replication_page.py`)

A pure builder with the signature of `schema_view.render_schema`: it returns markup for the
screen and plain text for `G` and `F`, both from one list of blocks.

### 8.1 Shared page helper

`_Page`, `Styled`, `_RULE` and the table cell types move from `ui/schema_view.py` to
`ui/info_page.py` as `InfoPage(label_width)`, `Styled`; `schema_view` imports them (its label
width of 24 is a parameter). The move is mechanical and covered by the existing schema page
tests, which must pass unchanged. The object tabs (`object-tabs-look`) will use the same module.

### 8.2 Blocks, in this order

1. **Banner** (verdict, coloured by level, as today) and the status line (live, interval).
2. **Graph** (section 10) with its legend.
3. **Facts to look at**, the findings of section 7 (warning-coloured title and the count when
   there are findings; success-coloured "none" otherwise), 20 lines per kind, then "N more not
   listed".
4. **Channels**: the summary table, columns `Channel`, `IO`, `SQL`, `Lag` (right-aligned, with
   the channel's own trend arrow), `Source`, `Delay`, `Workers` (`busy/total`), `Last error`
   (cut at 40 characters; whole in the copy). Threads are coloured `$text-success` for `Yes`
   and `bold $text-error` otherwise. An empty channel name shows as `(default)`.
5. **Channel blocks**, one per channel in table order, each a block with its own rule and title
   (`■ Channel 'a'`), facts in groups:
   `Source` (host:port, user, uuid, server id, SSL and cipher/TLS, compression, heartbeat,
   retry), `Position` (the six rows of today), `Applier` (state, workers table), `Delay`,
   `Last transaction` (queued and applied, with the timestamps), `Errors`, `Filters`, `GTID
   retrieved` (section 9). Rows without a value are left out.
   The workers table has `Worker`, `State`, `Applying / last applied`, `Last applied at`,
   `Apply time`, `Error`; worker errors are `bold $text-error`.
6. **Replication Clients** (section 8.3).
7. **Binary Logs** as today, with the new look.
8. **GTID**: server `Executed` and `Purged` (section 9).
9. **Galera / PXC** as today, with the new look.

A server with no channel starts at block 6, and shows the "No replication configured" line
only when nothing at all applies (as today).

Block title colours: `Facts` warning or success, `Channels` `$text-primary`, a channel block
`$text-accent`, `Replication Clients` `$text-secondary`, `Binary Logs` `$text-primary`, `GTID`
`$text-secondary`, `Galera` `$text-accent`. All theme variables; the thin rule above each block
is the one of the schema page.

### 8.3 Replication Clients block

A table, columns: `Host` (left; `socket` for a socket), `User`, `Streaming` (`GTID` or
`position`), `Open for` (`format_age`), `Encrypted` (`TLSv1.3` in `$text-success`, `no` in
`$text-warning`, `?` dim), `Compressed` (`zstd`/`zlib`/`yes` or `no`), `Sent` (`format_bytes`,
right-aligned), `Rate` (`format_rate`, right-aligned, dash when not known), `State`, `MySQL
replica`. The title carries the count; under it one summary line: "3 clients, 2 GTID, 1 position,
2 encrypted, 1 compressed". `State` is cut at 50 characters on the screen. The copy has the
open time as `12m 05s (725 s)`, the bytes as `1.4 GB (1503238553)`, the rate as `12.0 MB/s`.
The cipher is in the copy and in a dim second part of the Encrypted cell (`TLSv1.3
TLS_AES_256_GCM_SHA384`) when the width allows; otherwise only on the copy line.

### 8.4 Formats

`utils/format.py` gets `format_age(seconds)`: below 60 `45s`; below 3600 `12m 05s`; below
86400 `3h 20m`; otherwise `5d 4h`; `None` gives an empty string. And `format_rate(bytes_per_second)`
gives `12 MB/s` (the units of `format_bytes`, `0 B/s` for 0). The page, the findings and the
clients block use them; `copy_docs.format_seconds` is left as it is.

## 9. GTID sets

`ui/replication_page.py` has `gtid_entries(text) -> list[GtidEntry]`: it splits at commas and
at line breaks, trims, and splits each entry at the first colon into the UUID and the rest
(the rest is the ranges, and a GTID tag of MySQL 8.4 stays inside it: `uuid:tag:1-5`). An
entry with no colon is kept whole as an unknown form (shown plain).

- **Alignment.** Every entry is its own line at the same indent. The UUID is 36 characters
  long, so the ranges also start in the same column. The UUID is `$text-accent`, the colon dim,
  the ranges plain. A range text longer than 48 characters is broken at a `:` and the next
  line starts under the first range (hanging indent, as the grants table does).
- **Where.** `Executed` and `Purged` in the server GTID block (one sub-block each, with the
  number of UUIDs in a dim note); `Retrieved` in the channel block that owns it. The union
  (`gtid.retrieved`) is removed from the data model.
- **Copy.** The same lines, plain, with the same indent.

## 10. The graph

### 10.1 History

The view keeps `self._lag_history: list[dict[str, int | None]]`, one dict per load (channel
name to lag, `None` for `NULL`), capped at the window (`_LAG_WINDOW_SECONDS // interval`).
Only loads add to it (`R`, `L`, first open); there is no background sampling (decision 2).
The series of a channel is read from it when drawing, with `None` for a load in which the
channel was not present. A channel that has no value in the whole window leaves the legend. A
disconnect, a reconnect or a changed `ServerInfo` clears the history (a stale line is worse
than a short one). The per-channel trend arrow is `lag_trend` of that channel's series.

### 10.2 `render_multi_timeseries` (`renderers/chart.py`)

```python
def render_multi_timeseries(
    lines: list[ChartLine],      # name, values (float | None), style
    width: int, height: int, interval: int, window_seconds: int,
    *, unit: str = "", y_max: float | None = None,
    value_fmt: Callable[[float], str] | None = None,
) -> str:                        # markup
```

Same frame as `render_timeseries` (y gutter, `└` axis, `-30m` and `now`), same dot grid and the
same right-to-left fill, so one line looks exactly like today. Each line has its own grid;
the final cell is the OR of all grids. `None` values are skipped, and the vertical join to the
previous point is not drawn across a gap (a gap stays a gap). The y maximum is the highest value
of any line with the existing floor (5 s) from `_render_lag_chart`.

**Rule for a shared cell** (a braille cell has one colour): the cell takes the style of the line
with the **highest value in that cell column** (the worst lag is on top). Lines with exactly
equal values in that cell column coincide and are **interleaved along x**: cell column `c` shows
the `c mod n`-th of the `n` coinciding lines, in legend order. When all lines are equal (the
usual healthy case: every channel at 0), each channel shows as segments of its own colour on
the same row; y is never offset, and `NULL` stays a gap. The output is a
string of rows, each row a run of cells grouped by style into `[style]...[/]` spans, so the
markup stays short. The gutter and the axis are dim.

Styles come from one palette of theme variables in the order `$text-accent`, `$text-warning`,
`$text-success`, `$text-primary`, `$text-secondary`; the sixth and later channels cycle with the
legend marker changed (`■`, `▲`, `●`, `◆`) so two lines never look the same in the legend.
`$text-error` is not in the palette (red means a fault). A channel keeps its palette index
while the view is open (by first appearance), so its colour does not change when another
channel appears. The plain text variant is not needed (the graph is not in the copy, as today).

### 10.3 Full size at once (R7.6)

`ReplicationView` stores the draw request (`self._chart_args = (history snapshot, interval)`)
instead of drawing from `self.size.width`. `_draw_chart()` reads the **width of the widget that
shows the chart** and returns without drawing while it is 0 (after `log_graph_draw` in the
application log, as the Monitoring sub-tab does); `on_resize` calls it again. The widget is
laid out when the tab is first shown, which sends a `Resize`, so the chart appears at full width
the first time and after a terminal resize, with no second load. The legend is a separate
`Static` under the chart and needs no width. The same change is applied to the InnoDB Status
view if its chart shows the same fault (task 9).

## 11. The view (`ui/screens/administration.py`)

`ReplicationView` keeps `_live`, `_interval`, `_fetching`, `_loaded_once` and the loading
(`_start_load`), and gets: `_features`, `_lag_history`, `_client_bytes`, `_chart_args`,
the colour map of the channels. Widgets (`compose`): banner, status, chart, legend, body. The
body is one `Static` with the page markup as today; the summary table and the blocks are part of
it (one scroll, one copy). `copy_doc` returns the plain page text (`info_document("Replication",
text)`); the graph is not in the copy, the legend values are (they are the summary table's lag
column). Keys, `L`, `I`, `R`, `G`, `F`, the focus frame, the help topic id
`administration/replication` and the footer keys do not change.

## 12. Removal from Monitoring

| Item | Change |
|---|---|
| `ui/screens/monitoring.py` | Delete `ReplicationMonView`, its CSS, the "Replication" `TabPane` (`mon-tab-replication`), the `log_graph_draw` use that only it needed, and the module docstring mention |
| `services/monitoring_sampler.py` | Delete `_reads_replication`, the `fetch_replication` call, the `replication`, `replication_error`, `lag_series` fields of `MonitoringHistory`, `HistoryView` and `record(...)` |
| `help/monitoring/replication.md` | Delete; `monitoring/panel` and `guides/read-replication-lag` point to `administration/replication` |
| `docs/monitoring.md`, `docs/key-reference.md`, `docs/architecture.md` | Remove the sub-tab; the key reference loses the sub-tab keys if it lists them |
| Tests | `tests/ui/test_monitoring.py` (sub-tab body test), `tests/ui/test_monitoring_graph_render.py` (the replica case moves to the Administration view test), `tests/services/test_monitoring_sampler.py` (`test_non_lost_replication_error...`, the lag series tests) |
| `ServerInfo.replica_channels` | Stays: it is also the server role detection (`detection.py`) |

After the removal a Monitoring tick sends no replication statement (R1.2): one statement less
on a server with channels, no change on other servers; the tick statement count asserted by the
`remote-connection-speed` tests is checked for a server with channels.

## 13. Cost

Statement counts per load, as implemented and asserted by tests
(`tests/services/test_replication.py`, "Statement counts per load"). They match the table in
section 3:

| Server | Statements | Which |
|---|---|---|
| A replica with channels and no client | **7** | variables, replica status, channels, workers, binlog status, binlogs, clients (before: 6) |
| A source with clients (one dump thread with status, `SHOW REPLICAS`) | **7** | variables, replica status, binlog status, binlogs, clients, client status, `SHOW REPLICAS` (before: 5) |
| A standalone server | **5** | variables, replica status, binlog status, binlogs, clients (before: 5; the old `SHOW REPLICAS` read is replaced by the clients read) |

A filters statement is added only when a `Replicate_*` column of a channel is not empty, the
legacy channel form replaces the channel statement on a server that lacks the 8.0 columns,
and the wsrep status is read on a Galera node only. A Monitoring tick sends no replication
statement any more (one statement less on a replica). All reads are on the worker over the
Monitoring connection, none on the UI thread. The reads touch tables of one row per channel
or worker and the thread list once (filtered on the command); `status_by_thread` is read for
the dump threads only. The time is the round trips, so on a slow link a replica costs one
statement more per load than before.

**Not measured:** the agent has no access to the user's servers, so the **times** of a load on
a real server (local or over a slow link) were not measured by the agent. The statement counts
are from the code and its tests, not from a timing run. The user used the tab on real servers
and confirmed it works.

## 14. Risks and unverified points

1. **Real rows were not seen.** The local server has no channel and no binlog client. The
   column lists and the status variable names are verified; the content of a real channel row
   (for example `Replica_SQL_Running_State`, `Source_UUID`), the `Binlog Dump GTID` state texts
   and the thread host of a remote client are not. They are checked on the user's replica; the
   tests use fake rows.
2. **Visibility of other users' threads.** It is not verified what `performance_schema.threads`
   returns to an account without `PROCESS`. If threads of other users are hidden, the client
   list can look empty. The design does not try to detect this (no extra statement); the help
   topic says that the list needs an account that can see all threads. It is checked in task 11
   with an account without `PROCESS`; only the user decides which server or test account
   is used for that.
3. **Match with `SHOW REPLICAS`** depends on `report_host`; it often does not match the peer
   address (NAT, names). Unmatched clients show a dim `-` by design. The leftover rule
   (section 6.3) assumes the client list shows every dump thread; an account that cannot see
   other users' threads could pair the wrong client with the one row left. The account
   visibility check (point 2) is still open.
4. **Old servers.** 5.7 and MariaDB are best effort: names mapped (section 5.2), 8.0 columns
   dropped (section 5.3). Not tested on a real 5.7 or MariaDB server.
5. **Group Replication channels** (`group_replication_applier`, `_recovery`) may appear in the
   performance_schema tables; they are shown as channels like the others, and not special-cased.
6. **Many channels or workers.** The workers table is cut at 8 per channel, the findings at 20
   per kind, the legend and palette cycle after 5; a server with dozens of channels is
   readable but long.

## 15. Tests

- **Reader** (`tests/services/test_replication.py`): a fake connection with several channels
  in statement 3, none, `NULL` lag, a failing worker, `SHOW SLAVE STATUS` old names, a missing
  performance_schema table, legacy statement 3, no filters statement when no `Replicate_*`
  value is set, statement counts of section 3, `scope` argument gone.
- **Clients** (`tests/services/test_replication_clients.py`): none (one statement), one with
  status (two), the unique match, the ambiguous match, an empty host, `GTID` and `position`,
  `TLSv1.3` and empty, `zstd`, `zlib`, a socket, statement 9 failing (unknown, not "no"), the
  bytes rate (first load, second, counter reset, client gone).
- **Findings** (`tests/services/test_replication_findings.py`): each rule, a delayed channel
  inside and beyond its delay, many channels, the verdict wording, the 20-line cut.
- **Page** (`tests/ui/test_replication_page.py`): summary table, blocks, the GTID lines (one
  UUID per line, equal indent, tag, wrap, empty, per channel), human readable time and
  bytes, the copy text, light and dark theme words (no hard-coded colour names in new code).
- **Formats** (`tests/utils/test_format.py`): `format_age`, `format_rate`.
- **Chart** (`tests/renderers/test_chart.py`): one line equals the old chart; two lines, the
  shared cell rule, a gap, equal lines, the legend palette, cycling.
- **View** (`tests/ui/test_replication_view.py`): two channels, summary, graph at full width in
  a hidden tab after the tab is shown (R7.7), history per channel, a reconnect clears it.
- **Removal**: no Replication tab in Monitoring, the sampler records no replication, the help
  coverage tests pass, the schema page tests pass unchanged after the `InfoPage` move.

## 16. Docs and help

`help/administration/replication.md` is rewritten (What it is, Using this view with the blocks
and the new summary, DBA notes on delay versus lag, workers, GTID reading, who reads the binlog
and why encryption and compression matter); `monitoring/panel` and `guides/read-replication-lag`
are updated; `docs/administration.md` (Replication), `docs/monitoring.md`, `docs/architecture.md`
(modules, the removed sampler read), `docs/key-reference.md` if needed, `README.md`, `ROADMAP.md`,
`CHANGELOG.md`, and the decision log are aligned when the spec is done. No customer, profile or
server name appears in any of them.

## 17. Order of work (for `tasks.md`)

1. `utils/format.py` helpers and tests.
2. `ui/info_page.py` (move from `schema_view`), schema tests unchanged.
3. Data model and legacy names in `services/replication.py`.
4. SQL files, channel and worker readers, filters, features and fallbacks.
5. `services/replication_clients.py`, rate, match.
6. `services/replication_findings.py`.
7. `renderers/chart.py` multi-line.
8. `ui/replication_page.py` (summary, blocks, clients, GTID).
9. View: page, chart at full size, history; InnoDB Status chart check.
10. Remove the Monitoring parts.
11. Help, docs, real-server check (read-only), numbers into section 13.

## 18. Amendment 1 (approved by the user, later session): graph and sub-tabs

Requirements: "Amendment 1" of `requirements.md` (A1 to A4). It replaces section 10.1 (history),
10.2 (the shared-cell rule and the fixed window) and 11 (one `VerticalScroll` view). Sections 3 to
9 and 12 to 16 are unchanged, except that section 8 is split in two (18.5).

### 18.1 Samples and the window (A1)

The history is a list of `Sample(time, lags)` with the monotonic time of the load and one dict
per load (channel name to lag, `None` for NULL), capped at **1000 samples** (a few KB). The cap
does not depend on the interval any more. `_lag_window` and `_LAG_WINDOW_SECONDS` go away.
A new `ServerInfo` or a lost connection clears it, as today.

`render_multi_timeseries` is replaced by `render_sample_chart(lines, times, width, height, ...)`
in `renderers/chart.py`:

- `dot_cols = (width - gutter) * 2`. The newest `n = min(len(times), dot_cols)` samples are
  drawn; sample `k` of them is dot column `dot_cols - n + k`. One dot column is one sample;
  neighbouring samples are always in neighbouring columns, so the vertical join of the line
  always connects (the cause of "a dot, a gap, two dots" is gone).
- x labels: the left label is the age of the oldest drawn sample (`times[-1] - times[-n]`,
  written with `format_age`: `-14m`), the right label `now`. If the largest gap between
  neighbouring drawn samples is more than twice the smallest, the left label gets a `~`
  (`~-14m`). With one sample there is no left label.
- The y axis is as today: the highest value of any drawn line, never below the 5 s floor.
- Colours are theme variables as today; the result is markup.

The monitoring graphs and `render_timeseries` are not touched.

### 18.2 Equal lines: only the first is visible (A2.5)
The user chose the fallback after checking the spread in the real app. Inside
`render_sample_chart` every line is drawn at its **true** dot row (no shift, no offset rows).
The colour of a braille cell comes from one function, `_cell_owner` (it replaces
`_spread_lines`): of the lines that draw in the cell, the one with the highest value in that
cell column owns it; of equal values the first in legend order. So of equal lines only the
first is visible. `None` is a gap and never a line at 0. The single-line chart of the channel
tabs is unchanged. There is no `spread` flag and no note under the legend; the legend carries
the exact values and every channel has its own graph in its tab. The braille look
("2 dots + space") is font rendering and is accepted (requirements decision 7).
Constants (`ui/replication_graph.py`): `CHART_HEIGHT` 6 becomes `GENERAL_HEIGHT = 12` and
`CHANNEL_HEIGHT = 8`; `Y_FLOOR` 5 becomes 3. The General tab already scrolls, so the height
costs nothing in layout.

### 18.3 The view with sub-tabs (A4)

`ReplicationView` becomes a plain `Vertical` (it no longer scrolls itself) that holds:

```
ReplicationView (Vertical, focusable false)       BINDINGS R L I G F as now
  #repl-banner    #repl-status                      always visible
  TabbedContent #repl-tabs
    TabPane "General"          id repl-tab-general
      VerticalScroll #repl-general   (chart, legend, body)
    TabPane "channel: a"       id repl-ch-<palette index>
      VerticalScroll                 (channel chart, channel body)
    ...
```

- Each tab pane holds a `VerticalScroll` (focusable, arrow, page, home and end keys) with the
  focus frame of the other panes (`$border` on focus, `$boost` background). The keys `R`, `L`, `I`,
  `G`, `F` are bindings of `ReplicationView` and bubble up from the focused pane. The existing
  test for the keys is kept and extended (`tests/ui/test_replication_view.py`).
- **Pane ids** are `repl-ch-<palette index>` (the palette index of the channel is unique and
  stable while the view is open, and a valid id; the channel name is not).
- **Updating in place.** After each load `_sync_tabs(info)` compares the channel names with the
  panes: it adds a pane for a new channel (`TabbedContent.add_pane`), removes the pane of a gone
  channel (`remove_pane`), and updates the `Static`s of the others. The active tab is never
  changed by a load; a removed active tab falls back to General. Scroll offsets are not
  touched. The awaitables of `add_pane` and `remove_pane` are handled with `call_after_refresh`
  (checked in the first test, since these calls complete asynchronously in Textual 8.2.8).
- **Tab labels.** `channel: <name>` or `channel: default`, a name over 24 characters is cut with
  `…`. The label is `Content.from_markup("[bold $text-accent]channel: a[/]")` with the channel
  colour (`replication_graph.channel_styles`); it is updated when the palette changes. If a theme
  variable cannot be resolved in a tab title, the label falls back to plain text and the test
  of the label colour documents it.
- **Chart widgets.** The combined chart and each channel chart are `_ChartStatic` widgets (the
  class that already redraws on `on_resize` and skips drawing while its width is 0). A pane that
  is not shown has width 0, so it draws at full size when it is shown (R7.6 for each chart).
- **Copy and save.** `copy_doc` is unchanged: the whole report (`replication_copy_text`), which
  now has the verdict, the general blocks and every channel's blocks in tab order.
- **Focus on a tab switch.** Switching a sub-tab moves focus to the pane's `VerticalScroll`, so
  the scroll keys work at once.

### 18.4 The channel graph (A3)

A channel pane has a `_ChartStatic` with one `ChartLine` (the channel's own series, its own y
scale with the 5 s floor, its channel colour) over the same `Sample` list, drawn with
`render_sample_chart`. A channel whose lag has no value in the window has no chart and a dim
line "No lag value in the window." (NULL means not replicating; the findings say why).

### 18.5 The page builder (section 8, split)

`ui/replication_page.py` gets two entry points besides the copy text:

- `render_general(info, trends, styles, fmt, width)`: findings, summary table, clients, binary
  logs, GTID, Galera.
- `render_channel(info, channel_name, trends, styles, fmt)`: the blocks of today's
  `_channel_block` for one channel.

`render_replication` is removed from the view (kept for the tests only if still used) and
`replication_copy_text` builds from the same functions in the order General then channels, so
the copy equals what the tabs show. The channel block keeps its title (`■ Channel 'a'`) in the
channel colour, so the copy and a pane still say whose it is. The summary table in General
shows the channel name in its colour as before; it is a list, not a link.

### 18.6 Help (A4.7)

`help/administration/replication-channel.md` (new, topic `administration/replication-channel`,
parent `administration/replication`): What it is, Using this view (the blocks of a channel, the
graph of the channel, how to read "applied after commit", workers and errors), DBA notes.
`administration/replication` is updated for the sub-tabs and the changed graph (task 11). The
channel panes declare the new topic through `help_topic`; the General pane declares
`administration/replication`.

### 18.7 Risks of the amendment

1. **Dynamic tabs in Textual 8.2.8.** `add_pane` and `remove_pane` are asynchronous and
   changing tabs during a refresh can lose the active tab; tested with a load that adds and one
   that removes a channel while another tab is active.
2. **Theme variables in a tab title** are untested; fallback to plain text (18.3).
3. **Hidden equal lines:** a later line equal to an earlier one is not visible in the combined
   graph. The legend values and the per-channel graph are the answer; the rule is
   deterministic (legend order).
4. **Uneven samples** (manual `R`) make one dot a different time span; the `~` in the label says
   so. The graph is exact in value, approximate in time.

### 18.8 Tests

As in the amendment of the requirements, and: one dot per sample with 5 s, 30 s and 60 s
intervals and more or fewer samples than columns (no gaps, newest at the right edge); the label
from timestamps and the `~` mark; the fallback for two and three equal lines, lines equal in part of
the window, the highest value in a shared cell, and no note; tab creation, addition, removal and the kept active tab; the label colour; keys from
a channel pane; copy has General then every channel; a hidden channel tab draws at full width
when shown; the help coverage tests with the new topic.

## 19. Amendment 2 (approved by the user, later session): fixed window, one height, round y axis

Requirements: "Amendment 2" of `requirements.md` (A6 to A8). It replaces the window, label and
height parts of section 18.1 and the 3 s floor of A5. The braille drawing stays (the hybrid of
flat glyphs was shown to the user and not taken, decision 11). `render_timeseries` and the
Monitoring graphs are not touched.

### 19.1 Window and labels (A6)

- `dot_cols = (width - gutter) * 2`; `window_s = dot_cols * interval`. The view computes it
  from the chart width and the current refresh interval and stores it per chart; it changes only
  in `on_resize` (a new width) and when the interval changes (`I`). A new sample never changes it.
- Right edge = the time of the newest sample (the draw follows a load). The left label is
  `-` + `format_age(window_s)` (`-8m 20s`), the right label `now`. The `~` mark is removed.

### 19.2 Placement by time (A6.3)

- A sample at time `t` is dot column `dot_cols - 1 - round((t_newest - t) / interval)`;
  columns below 0 are not drawn. Two samples in one column: the newest wins.
- Neighbouring drawn samples are joined (the vertical join of the line) when their time gap is
  at most `1.5 * interval`; a longer gap is left empty (live off, a manual `R`, a lost
  connection). `NULL` is a gap as before.
- After an interval change the older samples keep their times, so they are placed by the new
  interval: closer samples share columns (newest wins), wider ones leave gaps. This is the truth
  of the data; the history is not cleared.
- The cap of 1000 samples stays (safety).

### 19.3 Height and y axis (A7, A8)

- One constant `GRAPH_HEIGHT = 10` for the General and the channel graphs (replaces
  `GENERAL_HEIGHT` and `CHANNEL_HEIGHT`).
- `Y_STEP = 40` (replaces `Y_FLOOR`): top = `Y_STEP * max(1, ceil(max_value / Y_STEP))`
  over the samples drawn in the window; labels the top (`40s`, `80s`, `120s`) and `0`. The same
  for General and each channel graph.

### 19.4 Tests

- The window: `dot_cols * interval` for several widths and intervals; unchanged by new samples;
  changed by a resize and an interval change; the label text.
- Placement: regular samples give one dot per column with no gap; a sample 1.3 intervals late
  is joined, one 2 intervals late leaves a gap; two samples in one column (newest drawn); samples
  older than the window are not drawn; an interval change keeps the times.
- Y axis: 0 to 40 s gives a top of 40; 41 s gives 80; 120 s gives 120; 121 s gives 160; the top
  shrinks when the high value leaves the window.
- Height: every replication chart is 10 rows plus the two axis rows.
- The equal-lines fallback, `NULL` gaps, colours, sub-tabs and the copy stay as they are.

## 20. Results: what changed after the first build

The first build (tasks 1 to 10) was tried by the user in the real app. Each finding and its fix:

1. **Leftover match.** A real server had an empty `Host` in `SHOW REPLICAS`, so the host rule
   never matched. Fix: after the host pairs, one client and one row left over are paired; an
   unmatched client shows a dim dash (requirements decision 6, section 6.3).
2. **Equal lines hid each other / interleave read as a dashed line.** Fix in steps: sub-tabs
   with a graph per channel (Amendment 1), equal lines drawn apart (built and tried), then the
   user chose the fallback: of equal lines only the first in legend order is visible, every line
   at its true row (`_cell_owner`, section 18.2).
3. **Gaps in the line ("a dot, a gap, two dots").** The old window placed samples by age, so
   the dots fell several columns apart. Fix: one dot per sample (Amendment 1), then a fixed
   window with samples placed by time and joined up to 1.5 intervals (Amendment 2). The
   remaining "2 dots and a space" look is how the terminal font draws braille; accepted.
4. **The page was long.** Fix: General and one sub-tab per channel, with the keys working
   from any tab (section 18.3).
5. **The graph window changed all the time.** Fix: window = dot columns times the refresh
   interval, recomputed only on a resize and an interval change (section 19.1).
6. **The General graph was higher than the channel graphs.** Fix: one height of 10 rows
   (section 19.3).
7. **The y axis started at an odd value.** Fix: it ends at 40 s and grows in steps of 40 s
   (section 19.3).
8. **A font for flatter lines.** A terminal app cannot ship a font. A hybrid with solid glyphs
   was shown to the user in their terminal and not taken; braille stays (decision 11).
9. **Found along the way:** the InnoDB Status chart drew small first (same fault as the
   replication chart); it now draws at full size at once and its pane scrolls with the keys.
   The reader did not map the old `SHOW SLAVE STATUS` column names; it does now (section 5.2).
10. **Docs and help** (task 11): help topics `administration/replication` (rewritten) and
    `administration/replication-channel`, `monitoring/panel` and `guides/read-replication-lag`
    updated; `docs/administration.md`, `docs/monitoring.md`, `docs/architecture.md`,
    `docs/key-reference.md`, `README.md`, `CHANGELOG.md`, `ROADMAP.md`; decision MDBA-0037.

Open points that stay open: the account without `PROCESS` (risk 2) was not checked by the
agent, a real MySQL 5.7 or MariaDB server was not tried (risk 4), and no times were measured
(section 13).
