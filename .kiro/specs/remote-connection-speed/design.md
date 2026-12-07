# Remote Connection Speed Design

Status: Done 2026-12-07 (implemented and confirmed; results in 11.1 and 11.2)

Requirements: `.kiro/specs/remote-connection-speed/requirements.md`.

## 1. Summary

Cost on a slow link is the number of statements sent one after another. This
design removes statements in six places, and measures the result with a
statement count in `app.log`.

| Area | Today (Aurora, 330 ms) | After |
|---|---|---|
| Monitoring tick (standalone, Aurora, primary) | 10 statements, 3.3 s | 2 statements, about 0.7 s |
| Monitoring tick (replica) | 10 statements | 3 statements, about 1 s |
| Server detection at connect | 7 statements | 1 (3 to 4 if `performance_schema` is not readable) |
| Session setup (UI and Monitoring) | 3 statements each | 1 each (3 only on a server that lacks a variable) |
| SQL Workspace, per run | 1 extra `SELECT DATABASE()` | 0 for known statements |
| Visibility | none | `statements=N` on every load line |

Two findings shaped the tick (requirements open question 1). Both were
measured on a local MySQL 8.4.10 and are in section 3:

1. `performance_schema.global_status` has no `Com_select`, `Com_insert`,
   `Com_update` or `Com_delete` (the Throughput graphs). The statement summary
   table (`events_statements_summary_global_by_event_name`) was tried as the
   source: a short controlled test gave equal changes, but the user found
   (2026-12-07) that it behaves differently from `Com_*` in general, so it is
   **not used**. Bad data is worse than one more round trip. The counters stay
   on `SHOW GLOBAL STATUS`.
2. Multi-statement mode would also give one round trip, but it is a
   connection-wide flag on the connection that runs all Administration loads.
   Decision 2026-12-07: not used.

Recommendation: **`SHOW GLOBAL STATUS` plus one `UNION ALL` select** for
variables, history length, and lock waits (two round trips, exact values, no
connector mode), with a fallback to separate statements when `performance_schema`
cannot answer (section 4.3).

## 2. Where the time goes (read from `sql.log`, Aurora run, 2026-12-07)

- Every statement costs 0.31 to 0.34 s, whatever it does.
- One tick (`app.log`: `monitoring.tick ms=3282`) is these statements, in
  order: `monitoring.status`, `monitoring.variables`, `monitoring.history_list`,
  `administration.locks`, `administration.replication.vars`, `.replica`,
  `.replicas`, `.binlog_status` (twice: `BINARY LOG STATUS` then `MASTER
  STATUS`), `.binlogs`. That is 10.
- Connect: 3 + 3 `SET SESSION` (UI and Monitoring), then 7 detection statements
  on the UI connection (`server.detection`: version, then one `SHOW GLOBAL
  VARIABLES LIKE` for each of `aurora_version`, `aurora_server_id`,
  `innodb_version`, `wsrep_cluster_name`, `innodb_read_only`, then the session
  read).
- Run in the Workspace: `workspace.session | SELECT DATABASE()` after every
  batch.

## 3. Combined Monitoring read: options compared

The tick needs: status counters (about 500 rows), 3 variables, the history list
length, and two lock-wait numbers (blocked sessions, longest wait).

### Measurements

Local MySQL 8.4.10 through a small TCP proxy that delays every packet by 165 ms
each way (about the Aurora tunnel). The proxy delays by arrival time, so
packets do not queue behind each other. The proxy script was temporary and has
been removed. Server work is a few milliseconds, so these numbers are almost
pure round trips; they say nothing about Aurora server time.

| Strategy | Statements | Time per tick-read |
|---|---|---|
| Separate (today): status, variables, history list, lock waits | 4 | 1.34 s |
| One `UNION ALL` select | 1 | 0.34 s |
| One multi-statement request (same 4 statements, `nextset()`) | 1 | 0.34 s |

Without the proxy (server time only): 4.1 ms for the 4 separate statements and
for the union, 1.6 ms for the multi-statement request.

Value check (local, same server):

- `performance_schema.global_status` returned 330 names; `SHOW GLOBAL STATUS`
  returned 497. All 27 names the dashboard reads are in `global_status` except
  the four `Com_*` counters above (`Com_select` 6385 against 4893 from the
  statement summary table).
- `performance_schema.global_variables` returned the same three values as
  `SHOW GLOBAL VARIABLES`; the history length and lock-wait aggregates were
  readable in the same select.
- A multi-statement request that fails in the middle returns the earlier result
  sets, raises at `nextset()`, and leaves the connection usable.
- With `lower_case_table_names=2`, `USE MYSQL` gives `DATABASE() = 'mysql'`
  (used in section 7).

### Options

**A. Multi-statement request** (`client_flags=[ClientFlag.MULTI_STATEMENTS]`,
then `nextset()`). The connector has no `allow_multi_statements` option in 9.7,
only the flag.

- For: one round trip for everything, including replication reads. The four
  statements stay as they are, so `SHOW GLOBAL STATUS` is exact and nothing
  depends on `performance_schema`. Fixed text only.
- Against: the flag is connection-wide (the C extension has no runtime switch;
  checked). The Monitoring connection also runs all Administration loads, so a
  SQL injection mistake anywhere in them would allow stacked statements. The
  protocol rule becomes "no user text on this connection, ever", which only
  review and tests can keep true. An error in the middle skips the statements
  after it, so a failure in lock waits (last) is fine but any reordering needs
  care. `sql.log` needs one line per piece, which the connector does not time
  per piece.

**B. One `UNION ALL` select for all of it.** Rejected twice: `global_status` lacks
the four `Com_*` counters, and the statement summary table that could replace
them does not behave like `Com_*` (decision 2026-12-07). It would break the
"same data" rule.

**C. `SHOW GLOBAL STATUS` plus one `UNION ALL` select.** Now the recommendation.

- For: 2 round trips (inside the requirement: "one, at most two"). Plain SQL,
  no connector mode, no change to the connection. Status values, including
  `Com_*`, are exact. Extra data (replica variables) can join the same select
  as more rows.
- Against: the select needs `performance_schema.global_variables` and
  `sys.innodb_lock_waits` (which reads `performance_schema`). If one is missing
  the whole select fails, so there is a fallback (4.3). On Aurora
  `performance_schema` may be off; not yet measured.

**D. Separate statements, slow data read less often** (requirements idea 3).
Variables rarely change: read them once per connection and every 60 ticks. Tick
becomes 3 statements. This is the fallback that needs no `performance_schema`.

### Recommendation

Implement **C** with **D** as its fallback (today's statements minus the
repeated variables read). **A** is not built (decision 2026-12-07).

The code has one seam, `TickReader` with `read(raw) -> TickData`, and two
implementations (`combined`, `reduced`).

## 4. Monitoring tick

### 4.1 Data returned

`TickData` replaces the pieces now returned from three separate functions:

- `status: dict[str, float]` (from `SHOW GLOBAL STATUS`, unchanged code).
- `variables: dict[str, str]` (`max_connections`, `innodb_buffer_pool_size`,
  `innodb_page_size`, plus replica variables on a replica).
- `history_list_length: int` (`-1` when absent, as today).
- `lock_extras: list[tuple[str, str]]` (same text as today: `Blocked sessions`,
  `Longest wait`).

`Snapshot` keeps its fields; `fetch_snapshot` builds it from `TickData`. The
UI, the sampler history, and the rate code do not change.

### 4.2 The tick statements

Statement 1 is `SHOW GLOBAL STATUS`, unchanged. Statement 2 is one select with
rows of `(kind, name, value)`, all text (`CAST ... AS CHAR`, so no collation or
type mix in the union):

```sql
SELECT 'v' AS kind, VARIABLE_NAME AS name, VARIABLE_VALUE AS value
  FROM performance_schema.global_variables
 WHERE VARIABLE_NAME IN ('max_connections', 'innodb_buffer_pool_size', 'innodb_page_size')
UNION ALL
SELECT 'm', NAME, CAST(`COUNT` AS CHAR)
  FROM information_schema.innodb_metrics WHERE NAME = 'trx_rseg_history_len'
UNION ALL
SELECT 'l', 'waits', CAST(COUNT(*) AS CHAR) FROM sys.innodb_lock_waits
UNION ALL
SELECT 'l', 'longest', CAST(IFNULL(MAX(wait_age_secs), 0) AS CHAR) FROM sys.innodb_lock_waits
```

The SQL lives in `src/mydba_tui/sql/monitoring/tick.sql` (the directory has a
README only), loaded with `load_sql`. The variable list is one constant shared
with the `reduced` reader. Locally this select ran as written on 8.4.10.

Why this equals today's values:

- `performance_schema.global_variables` returned the same three values as
  `SHOW GLOBAL VARIABLES`; the history length is the same table as today.
- `COUNT(*)` over `sys.innodb_lock_waits` equals the rows `lock_waits.sql`
  returns (it only adds `LEFT JOIN`s on a unique key); a test compares both on
  the same fake data (story 1).

### 4.3 Fallback and memory

A per-connection object, `TickCapabilities`, lives on `ConnectionResult` (reset
on every reconnect, as the connection is new):

- `combined`: `unknown` (try it), `ok`, or `unsupported(reason)`.
- The tick sends `SHOW GLOBAL STATUS`, then, if `combined` is not
  `unsupported`, the select. If the select fails:
  - not a lost connection and the error is a structural one (missing table
    1146, view invalid 1356, unknown engine 1286, access denied 1044, 1142,
    1143, 1227): mark `unsupported(reason)`, log once at INFO (`Combined
    monitoring read not available: reason=...`, no SQL), and run the `reduced`
    reader for the rest of this tick.
  - any other error (timeout, lock wait, `max_execution_time`): `reduced` for
    this tick only; try the select again next tick.
  - lost connection: raised, as today.
- `reduced` reader (after `SHOW GLOBAL STATUS`): the history length from
  `innodb_metrics` and lock waits through `fetch_lock_waits` as today;
  variables are read once per connection and refreshed every 60 ticks. Tick =
  3 statements.
- If `reduced` also cannot read something, that value stays empty exactly as
  today (`-1` for the history length, no lock extras).

A test forces every branch with a fake connection (requirements story 6).

### 4.4 Replication in the tick

Today the tick runs the whole `fetch_replication` (variables, replica status,
replicas, binlog status twice, binlogs, worker query) on every server.

The Monitoring Replication sub-tab reads only `info.channels` and the lag
series (`ui/screens/monitoring.py`, `ReplicationMonView._build_body` and
`record`). It never shows the primary section. So:

- `ServerInfo.replica_channels > 0` (a replica, including an Aurora binlog replica): add `replica_parallel_workers` and `replica_parallel_type`
  to the tick select (rows of kind `v`), and send one more statement, the
  replica status in the form chosen in section 9. The busy-workers
  `performance_schema` query used in `_fetch_channels` is checked in task 6: if
  `_build_body` does not show busy workers, the tick does not send it. Tick =
  3 statements (or 4 with workers).
- `replica_channels == 0` (primary, reader, writer, standalone): no replication statement in the
  tick, no `replication` data (the tab shows its existing note).
- The full `fetch_replication` (primary section, binlogs, GTID, cluster) still
  runs when the Administration Replication tab loads.

This is narrower than requirement story 1, which also samples the primary
side. See open question 1 in section 13. The saving is 5 more statements on
a primary; nothing on screen reads them.

`fetch_replication` gets a `ReplicationSyntax` argument (section 9) and a `scope`
(`"all"` or `"channels"`), so the tick and the Administration tab share the
code.

## 5. Server detection at connect: one statement

Today: 7 statements in sequence on the UI connection. New: **one** select, in
the shape the user proposed (2026-12-07), over `performance_schema` and session
functions, rows of `(k, v)`:

```sql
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
  FROM performance_schema.threads WHERE PROCESSLIST_COMMAND LIKE 'Binlog Dump%'
```

Run locally on 8.4.10: it returns all rows in one statement (checked; a
standalone server gives `replica_channels=0` and `replica_hosts=NULL`). Not yet
run against a real replica; the Aurora probe and a test with fake rows cover it.

`performance_schema.threads.PROCESSLIST_HOST` is already the host without the
port (`information_schema.processlist.HOST` is `host:port`; both forms were
checked to parse locally). `GROUP_CONCAT(DISTINCT ...)` gives the comma-separated
list the user asked for, and `NULL` when no replica is attached. A replica with
several channels is one host. The text is cut at `group_concat_max_len` (1024 by
default), which is far above a realistic replica count.

The role is decided from the rows, with no further statement:

- `aurora_version` present: `reader` or `writer` from `innodb_read_only`
  (as today).
- Else `replica_channels > 0`: `replica` (a configured channel, running or
  stopped, the same set `SHOW REPLICA STATUS` returns).
- Else `replica_hosts` not empty: `primary` (a replica is connected right now).
- Else empty (standalone).

This is better than the old probes, not only faster:

- Old role detection needed `SHOW REPLICA STATUS` (`REPLICATION CLIENT`); a
  missing privilege was swallowed and the server looked standalone. The
  `performance_schema` tables need only `SELECT` on them.
- A connected dump thread (its host is in `replica_hosts`) is a replica that is actually attached, and it needs
  no `report_host` (which `SHOW REPLICAS` depends on).
- No version-dependent statement (`SLAVE STATUS` against `REPLICA STATUS`) in
  detection, so the version rule of section 9 applies only to the tick and the
  Administration tab.

Aurora adds one thing: `ServerInfo.replica_channels` is kept as a number for
every server, so an Aurora cluster that is a binlog replica of an external
source (open question 2, now answered by this design) keeps role `writer` or
`reader` in the status bar, but the tick reads replica status because
`replica_channels > 0`. Tick rule (replaces "role is replica"):
`replica_channels > 0`.

`replica_hosts` replaces `SHOW REPLICAS` in detection and gives the status bar
and Connection Manager the list of attached replicas at connect. The
Administration Replication tab keeps `SHOW REPLICAS` on demand, because it also
shows `Server_Id` and `Port`, which the process list does not have; that is one
statement on a load that already takes several, and only on a `primary`.

New `ServerInfo` fields: `lower_case_names: int`, `replica_channels: int`,
`replica_hosts: tuple[str, ...]`, `syntax` (section 9). The rest is identical. More
facts can be added later as extra rows at no round-trip cost.

**Fallback** (the select needs `performance_schema`, which on Aurora may be
off): on a structural error (1146, 1356, 1286, 1044, 1142, 1143, 1227; the same
list as 4.3) detection runs the previous form, which is 3 statements, and the
tool remembers it on `ServerInfo.detection_mode`:

1. `SELECT @@version, @@version_comment, @@hostname, @@port, CURRENT_USER(),
   DATABASE(), CONNECTION_ID()`
2. `SHOW GLOBAL VARIABLES WHERE Variable_name IN (...the same names...)`
3. Non-Aurora only: replica status, then `SHOW REPLICAS`, in the form from
   section 9 (version known from step 1).

Any structural failure of the select, including an account that cannot read
`replication_connection_configuration` or `threads`, uses the 3-statement
form. A test forces each case.

Statement counts: Aurora, standalone, primary, replica: **1** (was 7). A server
without `performance_schema`: the failed attempt plus 2 (Aurora) to 4
(standalone). Detection runs once per connect, so the attempt is not remembered.

Privileges: `SELECT` on `performance_schema` tables is normal for monitoring
accounts; `performance_schema.threads` shows all threads without `PROCESS`
(to be confirmed on Aurora in the probe, section 11).

## 6. Connecting: session setup

`apply_tool_limits` builds one statement from `TOOL_LIMITS`:

```sql
SET SESSION lock_wait_timeout = 5, innodb_lock_wait_timeout = 5, max_execution_time = 10000
```

On success: 1 statement (was 3). On error 1193 (unknown system variable, for
example `max_execution_time` on MariaDB) or any other error, it repeats the
variables one by one as today and logs the failed names once. A failure in the
single statement therefore costs 4 statements on a server that lacks a variable,
and only on that server. Return value (failed names) and the log line stay the
same.

The SQL log source stays `<role>.setup` (one line instead of three).

Connection order is unchanged (decision 2026-12-06). `profile.init_command`
still runs first, as typed.

Savings per connect: 4 statements (2 UI, 2 Monitoring) from setup, and 6 from
detection: about 3.3 s at 330 ms.

## 7. SQL Workspace: no `SELECT DATABASE()` per run

The connector does not parse session-state information (checked in the 9.7
package: `SESSION_TRACK` is a flag constant only), so the database cannot be
read from the reply. It is tracked in the client instead (requirements open
question 2).

`workspace/session_state.py` (new, no UI code):

```python
def database_effect(statement: str, current: str, lower_case: int) -> DatabaseEffect
```

returns one of:

- `Unchanged`: the statement cannot change the current database.
- `Set(name)`: `USE <name>` (plain or back-quoted name).
- `Unknown`: anything else that might.

Rules, using `sqlglot` already in the project for the first keyword, with a
plain tokenizer as backup if parsing fails:

- Unchanged: `SELECT`, `WITH`, `INSERT`, `UPDATE`, `DELETE`, `REPLACE`,
  `SHOW`, `EXPLAIN`, `DESCRIBE`/`DESC`, `SET`, `CALL` (a stored program cannot
  run `USE` and restores the database on exit), `CREATE`, `ALTER`, `TRUNCATE`,
  `GRANT`, `REVOKE`, `ANALYZE`, `OPTIMIZE`, `FLUSH`, `KILL`, `BEGIN`,
  `COMMIT`, `ROLLBACK`, `START`, `LOCK`, `UNLOCK`, `PREPARE`, `EXECUTE`,
  `DEALLOCATE`, `LOAD`.
- `Set`: `USE`.
- Unknown: `DROP DATABASE` or `DROP SCHEMA` (dropping the current database
  makes `DATABASE()` NULL; checked locally), `RENAME`, anything not listed, or
  anything that fails to parse.

`_execute_statements` applies the effect only after a statement ran without
error (a failed `USE` changes nothing). It keeps a local `database` and a
`needs_read` flag:

- `Set(name)`: value is the name as typed, lowercased when
  `ServerInfo.lower_case_names` is 1 or 2 (a server with `lower_case_table_names=2`
  returned `mysql` for `USE MYSQL`, checked locally); on `lower_case_names=0`
  the name is used as typed. This is the one case where the client could
  disagree with the server (a name with a different case on a case-sensitive
  server would simply error, so no disagreement).
- `Unknown`: `needs_read = True`.
- At the end of the batch, `_read_workspace_database` runs only when
  `needs_read` is set, and otherwise `_set_workspace_database(database)` runs
  without a statement when the value changed.

The status bar, autocomplete and prompt read `app.workspace_database` as
today. After a reconnect the value comes from detection (`current_database`),
unchanged. A test per statement kind covers the classifier; one test checks that
a `SELECT`-only run sends no `SELECT DATABASE()` through the fake connection.

## 8. Statement count in `app.log`

`log_sql` is the one place every statement passes (the SQL log says so), so it
counts:

- `logging/sql_log.py`: a thread-local counter, incremented in `log_sql`.
- `logging/timing.py`: `timed()` and `worker_span()` read the counter at start
  and end on the same thread and add ` statements=N` to the summary line. A
  load that runs on one worker thread (all of them since `ui-thread-free`) gets
  its own count. `log_load` takes an optional `statements` argument; callers
  that pass nothing keep the old text, so existing tests stay valid.
- Screen-change lines (`logging/nav.py`) show the statements sent by the
  worker spans they start only through those spans, so no change there beyond
  the span lines.
- A line never holds SQL text, only the number (requirements story 5). A test
  runs `timed` around two fake `log_sql` calls and asserts `statements=2`.

Statement-count tests (requirements story 1) use a fake connection whose
`cursor().execute` records each statement; assertions: tick = 2 statements on a
standalone fake, 3 on a replica fake, 0 replication statements for `reader`,
`writer`, `primary`, empty; detection = 1 (3 to 4 in the fallback); setup = 1.

## 9. Replication syntax by server version

New module `server/syntax.py`:

```python
@dataclass(frozen=True)
class ReplicationSyntax:
    replica_status: str   # SHOW REPLICA STATUS | SHOW SLAVE STATUS
    replicas: str         # SHOW REPLICAS | SHOW SLAVE HOSTS
    binlog_status: str    # SHOW BINARY LOG STATUS | SHOW MASTER STATUS

def replication_syntax(version: str, vendor: str) -> ReplicationSyntax
```

Rules from the decision of 2026-12-06, with one correction:

- MySQL, Percona, Aurora (they report the MySQL version): `REPLICA STATUS` and
  `REPLICAS` from 8.0.22; `SLAVE STATUS` and `SLAVE HOSTS` before. `BINARY LOG
  STATUS` from **8.2.0** (not "after 8.0"): 8.1 still needs `MASTER STATUS`,
  and 8.4 removed it.
- MariaDB (best-effort): `SHOW SLAVE STATUS`, `SHOW SLAVE HOSTS`, `SHOW MASTER
  STATUS`, which every MariaDB version accepts.
- A version that cannot be parsed: the newest form. A syntax error (1064) on
  one statement then switches that one statement to the older form for the
  rest of the connection, once, and logs it. This is the only case where a
  statement may be sent twice.

The syntax object is built once from `ServerInfo` and kept on it
(`ServerInfo.syntax`). `fetch_replication`, `detect`, and the tick take it as an
argument, and the Administration tab passes the same object, which also removes
the wasted `SHOW MASTER STATUS` there (requirements story 2).

Binlog status in `_fetch_primary` becomes one statement, not a try-and-fall-back.

## 10. Components and files

| File | Change |
|---|---|
| `services/monitoring.py` | `TickData`, `TickReader` (`combined`, `reduced`), `fetch_snapshot` builds `Snapshot` from it |
| `sql/monitoring/tick.sql` | new, the select in 4.2 |
| `services/monitoring_sampler.py` | uses `TickReader`; replication only for role `replica`; lock extras from `TickData` |
| `services/replication.py` | `ReplicationSyntax` argument, `scope`, no probes |
| `server/syntax.py` | new, section 9 |
| `server/detection.py` + `sql/server/detection.sql` | one select, role from the rows, 3-statement fallback; new `ServerInfo` fields |
| `connection/roles.py` | one `SET SESSION`, per-variable fallback |
| `connection/connector.py` | `TickCapabilities` on `ConnectionResult` |
| `workspace/session_state.py` | new, section 7 |
| `ui/screens/workspace.py` | `_execute_statements` uses the effect, reads the database only when needed |
| `logging/sql_log.py`, `logging/timing.py` | counter and `statements=N` |

No new dependency. No change to ADR-0008 (three connections stay). A new ADR
(MDBA-0030, round-trip rules: statement counts are a tested budget, combined
reads with a fallback, no multi-statement mode on shared connections) is written
with the implementation.

## 11. Aurora session: what, and when

Run **once**, after `design.md` is approved and after task 1 (the probe script)
is done, and before the combined reader is written (task 5, `tasks.md`). The result decides
whether the tick select (B) runs on Aurora or the fallback (D) is the real path,
and fixes the expected numbers in the acceptance tests, so it
is cheaper to run it before the code that depends on it than after.

Task 1 is a read-only probe, `scripts/probe_round_trips.py`, that uses the
app's own `connect()` with a stored profile (so the SSH tunnel is used). It
changes nothing on the server and takes a minute. It prints:

1. `@@performance_schema`, `@@version`, `@@lower_case_table_names`, the output
   of `SHOW GLOBAL VARIABLES LIKE 'aurora%'`.
2. For the tick select and the detection select (section 5), and each part alone: ran or error
   (number and text), rows, time over 10 runs (median and worst).
3. `SHOW GLOBAL STATUS`: time, row count (the fallback and a reference).
4. The `SET SESSION` with three variables in one statement: ran or error.
5. `SHOW REPLICA STATUS`, `SHOW REPLICAS`, `SHOW BINARY LOG STATUS` on the
   cluster endpoint and the reader endpoint: ran or error.
6. For the detection select: the rows it returns, and whether
   `performance_schema.threads` and `replication_connection_configuration`
   answer for this account (and without the `PROCESS` privilege, if you have
   a lesser account to try).

The probe has to be run against **both** the writer and a reader if both are
available; a reader is where `performance_schema` and `sys` usually differ.
You then paste the output, or leave it in `.agents/` and tell me where.

Expected result, to be confirmed: the tick select runs in one round trip plus
server time, so the tick is about 0.7 s (two statements). If it fails on Aurora (for example
`performance_schema` off), the fallback
`reduced` reader is used at about 1.0 s and the design stays valid; whether a
better fallback is worth building is decided from the probe numbers.

### 11.1 Results (2026-12-07, Aurora MySQL 3.12.0, `8.0.44`, over the SSH tunnel)

`scripts/probe_round_trips.py`, 5 runs per statement, writer (`Sportsbook_AM`,
`production-sportsbook-db-instance-1`) and reader (`Sportsbook_AM_RO`,
`instance-0`). Medians; writer first, reader second where they differ.

| Check | Result |
|---|---|
| Round trip floor (`SELECT 1`) | 322 / 326 ms |
| `@@performance_schema` | 1 on both |
| `lower_case_table_names` | 0 on both |
| `SHOW GLOBAL STATUS` | 333 / 334 ms, 571 / 563 rows |
| Tick select (4.2), all parts | ok on both, 6 rows, 336 / 337 ms (one round trip) |
| Tick parts alone | each ok, 326 to 337 ms |
| Detection select (5) | ok on both, 14 rows, 326 ms (one round trip, was 7) |
| `replication_connection_configuration`, `threads` | readable by the account on both |
| `SET SESSION` with three variables | ok on both, one round trip |
| `SHOW REPLICA STATUS`, `SHOW REPLICAS`, `SHOW MASTER STATUS` | ok |
| `SHOW BINARY LOG STATUS` | error 1064 on both (8.0.44): confirms the version rule |

What it means:

- Every combined read runs on Aurora with the current account, so the
  `combined` path is the real path; the fallbacks are for other servers.
- Tick: 2 statements, about 0.67 s, against 10 statements and 3.3 s today.
- Detection: 1 statement, about 0.33 s, against 7 and 2.3 s.
- Setup: 1 statement per connection, against 3.
- The writer has a connected binlog dump thread (`replica_hosts` = one host;
  `SHOW REPLICAS` also returns one row): an external binlog consumer. Role stays
  `writer` (Aurora rule); `replica_hosts` now shows it.
- Aurora reports `8.0.44`, not the `mysql_aurora` form, so the version rule
  applies directly.
- History list length: 4872 on the writer, 0 on the reader.

Not a design finding, recorded for later: in two of five probe runs the SSH
tunnel stalled mid-run (all threads idle, the client waiting for a reply that
never came, minutes long); three later runs had no stall. The probe runs on one
thread, so the tunnel forwarder (`connection/tunnel.py`) is the suspect. Added
to the backlog in `docs/21-project-status.md` as an investigation item.

### 11.2 After implementation (2026-12-07, same Aurora cluster)

Real code paths (`connect`, `detect`, `MonitoringSampler.sample_once`,
`fetch_replication`, `fetch_innodb_status`) on a worker thread, counting with
`statement_count()`:

| Action | Before | Writer | Reader |
|---|---|---|---|
| Session setup per connection | 3 statements | 1 | 1 |
| Server detection | 7 statements, 2.3 s | 1, 325 ms | 1, 325 ms |
| Monitoring tick | 10 statements, 3.3 s | 2, 669 to 673 ms | 2, 646 to 650 ms |
| Administration InnoDB Status | 4 statements, 0.98 s | 2, 673 ms | 2, 633 ms |
| Administration Replication | 6 to 7 statements, 1.96 s | 5, 1.88 s | 5, 1.61 s |

Detection gave `writer` / `reader`, `replica_channels=0`, and the writer's
attached binlog consumer in `replica_hosts`; the tick used the combined select
(`caps: ok`) on both.

Implementation notes (where the build differs from the text above):

- The tick select carries no replica variables: the Monitoring Replication
  sub-tab shows neither parallel workers nor busy workers, so the replica tick
  is `SHOW GLOBAL STATUS`, the select, and the replica status (3 statements),
  and `scope="channels"` skips the busy-workers query.
- Replication is read in the tick when `replica_channels > 0`, or when the
  server is unknown (no detection result), so no lag graph is lost.
- Detection fallback: the failed one-select attempt counts as a statement, so the
  fallback is 3 (Aurora) to 5 (standalone) statements. Detection runs once per
  connect, so the attempt is not remembered.
- InnoDB Status (requirements story 2): the history list length, deadlock
  counter and transaction summary are one select
  (`sql/admin/innodb_status_counters.sql`); `SHOW ENGINE INNODB STATUS` stays
  separate. Without the PROCESS privilege the select fails, the four separate
  reads run (each with its own message, as before), and the connection is
  remembered (weak set) so the select is not retried on it.
- Administration Replication stays at 5 statements: variables, replica status,
  replicas, binary log status, binary logs. The four `SHOW` statements cannot be
  part of a select; only the variables read could move into one. Left as is
  (on-demand tab; the wasted `SHOW MASTER STATUS` probe is gone).
- Workspace classifier (section 7): a plain keyword reader, not `sqlglot` (the
  first keyword after comments is all it needs). With
  `lower_case_table_names=2` a `USE` is `UNKNOWN` (the server is asked),
  because the reported case depends on how the database was created.
- Unparseable version: a rejected replication statement is retried once in the
  old form, per call (not remembered).

## 12. Task order

See `tasks.md` (11 tasks; the Aurora session is task 4, before the tick reader).

## 13. Open questions

1. ~~**Primary side in the tick.**~~ Answered 2026-12-07 (ok): replication is read in the tick only when `replica_channels > 0`. Original text: Requirement story 1 says replication reads run
   for `replica` and `primary`. Nothing in Monitoring shows the primary side
   (replicas, binlogs), so 4.4 reads only the replica status, and only on a
   `replica`. Confirm, or say which primary data Monitoring should show.
2. ~~**Aurora with binary log replication.**~~ Answered by the one-select detection: `replica_channels` is read for Aurora too, so a binlog-replica Aurora cluster is sampled.
3. ~~**Combined or batched.**~~ Answered 2026-12-07: no multi-statement mode; `SHOW GLOBAL STATUS` plus one `UNION ALL` select (two statements). The statement summary table is not used for `Com_*`.
4. ~~**`BINARY LOG STATUS` from 8.2.0.**~~ Answered 2026-12-07 (ok). This corrects the 2026-12-06 decision
   ("after 8.0"): 8.1 has no `BINARY LOG STATUS`. Confirm.
