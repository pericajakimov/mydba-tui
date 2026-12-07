# Remote Connection Speed Requirements

Status: Approved 2026-12-06; done 2026-12-07 (see `design.md` 11.2)

## Goal

The tool must be usable on a high-latency link, for example an SSH tunnel to a
production Aurora cluster, where every statement costs one network round trip
(about 330 ms in the measured run). The cost of an action is then the number of
statements it sends, one after another. This spec reduces the number of round
trips for the work the tool does all the time: Monitoring sampling, connecting,
and the SQL Workspace session. It does not change what the user sees.

It follows `app-logging` (the log made the problem measurable) and
`workspace-exit-speed` (which removes round trips from screen changes).

## Evidence (read from `app.log` and `sql.log`, Aurora run `a42176`)

- Latency floor: cheap statements (`SELECT DATABASE()`, `SET SESSION ...`,
  `SELECT schema_name FROM information_schema.schemata`) all cost 0.31 to 0.34 s.
  Statement cost is the round trip, not the work.
- **Monitoring tick:** each tick sends about 10 statements in a row:
  `SHOW GLOBAL STATUS`, `SHOW GLOBAL VARIABLES WHERE ...`,
  `innodb_metrics` (history list length), the lock-waits query, then the
  replication reads (`SHOW GLOBAL VARIABLES` again, `SHOW REPLICA STATUS`,
  `SHOW REPLICAS`, `SHOW BINARY LOG STATUS`, then `SHOW MASTER STATUS`, then
  `SHOW BINARY LOGS`). One tick took 3.26 to 5.1 s (`monitoring.tick`,
  `app.log`), with a 5 s interval. The Monitoring connection is busy about two
  thirds of the time, and every Administration load waits for it (they share
  its guard).
- The replication probe tries `SHOW BINARY LOG STATUS` and falls back to `SHOW
  MASTER STATUS`: one of the two is always a wasted round trip, repeated every
  tick.
- **Connect:** the three connections open one after another, about 2 s each
  (`profiles.connect` 7 475 ms in total). Each also runs its own session setup
  statements (`SET SESSION lock_wait_timeout = 5`, 0.32 s).
- **SQL Workspace:** after each statement, `workspace.session | SELECT
  DATABASE()` (0.31 s) reads the current database, one extra round trip per
  run.
- Replication and InnoDB Status loads are the only Administration loads over the
  500 ms line (1.96 s and 0.98 s), because they send several statements.

## Principles

- **Fewer round trips, same data.** What each screen shows must not change.
  Numbers, columns, and error messages stay the same.
- **Combine where it is safe, keep the fallback.** A combined read is the first
  choice. When the server or the account cannot run it (no
  `performance_schema`, missing privilege, old version), the tool SHALL fall
  back to the separate statements it uses today, and remember that choice for
  the connection.
- **Respect the supported servers (MDBA-0024).** MySQL 8.0, 8.4, 9.7 and later,
  Percona, Aurora first-class; MySQL 5.7 and MariaDB best-effort.
- **No new risk on the shared connection.** Combined reads still run under the
  connection guard, on the same threads as today. No SQL from the user is ever
  combined with the tool's own statements. Any multi-statement mode is limited
  to fixed text written in the code, never built from user input.
- **The SQL log stays truthful.** `sql.log` keeps one line per statement that
  reaches the server, with the source name, so the two logs can still be
  compared.

## User Stories and Acceptance Criteria

### 1. A Monitoring tick is one or two round trips

As a DBA on a remote server, I want live Monitoring to keep up with its
interval, and not to hold the connection while I use Administration.

- The system SHALL read status counters, the selected variables, the InnoDB
  history list length, and the lock-wait summary in as few round trips as
  possible: target one, at most two per tick. (Candidate techniques are in
  *Ideas for the design*.)
- The replication reads (variables, replica status, replicas, binary log
  status, binary logs) SHALL be sampled like the other Monitoring graphs (same
  tick, same interval), but only when the server is a replica or has replicas.
  WHEN the server is neither THEN the system SHALL NOT send any replication
  statement during sampling. (Decision 2026-12-06.) "Is a replica" is
  **already known**: server detection at connect sets `ServerInfo.role` (shown
  in the status bar): `replica` (replica status returned a row), `primary`
  (replicas are listed), `reader` or `writer` (Aurora, from `innodb_read_only`),
  or empty (standalone). Sampling SHALL use that value: replication reads run
  only for `replica` and `primary`; for `reader`, `writer`, and standalone they
  do not run. The value is refreshed on every connect and reconnect. No new
  probe is added. (Aurora uses storage-level replication, so its replica
  status is empty; an Aurora cluster with binary log replication enabled is an
  open point for the design.)
- The system SHALL choose the binary log statement from the server version
  and send only that one, never both and never expecting one to fail: MySQL
  8.0.x and older send `SHOW MASTER STATUS`; versions after 8.0 (8.2 and later,
  8.4, 9.x) send `SHOW BINARY LOG STATUS`. The same rule applies to `SHOW
  REPLICA STATUS` (8.0.22 and later) against `SHOW SLAVE STATUS` (older), and
  `SHOW REPLICAS` against `SHOW SLAVE HOSTS`. The version comes from server
  detection (`server/detection.py`, already read at connect), not from a probe.
  Percona and Aurora follow the MySQL version they report. (Decision
  2026-12-06.)
- WHEN a tick takes longer than its interval THEN the sampler SHALL NOT stack
  ticks; the next tick starts when the previous one is done (existing
  behavior stays).
- A Monitoring tick on the measured Aurora run SHALL drop from about 3.3 s to
  about 0.4 to 0.7 s (one to two round trips plus server time). A test with a
  fake connection that counts statements SHALL assert the statement count per
  tick.
- Values shown in Monitoring (rates, history list length, blocked sessions,
  longest wait) SHALL equal those from the separate statements for the same
  server state. A test SHALL compare combined and separate results for the same
  fake data.

### 2. Administration views read what they need in fewer round trips

- Server detection at connect SHALL send as few statements as possible. Today
  it sends 7 in sequence (`@@version`, then one `SHOW GLOBAL VARIABLES LIKE ...`
  each for `aurora_version`, `aurora_server_id`, `innodb_version`,
  `wsrep_cluster_name`, `innodb_read_only`, then the session query), about 2.3 s
  at 330 ms each. The variables SHALL be read with one `SHOW GLOBAL VARIABLES
  WHERE Variable_name IN (...)`, and the version and session facts with one
  `SELECT`, so detection takes two round trips. The role check SHALL use the
  version-based statement rule above. The result (`ServerInfo`) SHALL be
  identical.
- Views whose load sends more than one statement (Replication, InnoDB Status)
  SHALL be reviewed, and where statements are independent they SHALL use the
  same technique as story 1, or the same cached probe result.
- Replication on an Aurora reader (no binary log commands in use) SHALL NOT send
  binary log statements that the server cannot answer, after the first probe.
- The result shown SHALL stay the same.

### 3. Connecting sends fewer statements

- The UI and Monitoring connections send three `SET SESSION` statements each
  (`lock_wait_timeout`, `innodb_lock_wait_timeout`, `max_execution_time`, one
  round trip each; seen in `sql.log` as `ui.setup`), so about 2 s of setup per
  connection at 330 ms. They SHALL be sent in one round trip (a single `SET
  SESSION a=.., b=..`, or connection options), keeping the per-variable
  fallback when a server lacks one (for example `max_execution_time` on
  MariaDB).
- The session setup of a connection (`lock_wait_timeout`,
  `innodb_lock_wait_timeout`, and any other `SET SESSION` the tool sends) SHALL
  be one statement, or part of the connection options, not one round trip per
  variable.
- Connections still open one after another, as today (parallel connect was
  considered and dropped, decision 2026-12-06). A failure of the UI or
  Monitoring connection SHALL leave the same fallback and message as today.
- The `profiles.connect` worker line in `app.log` is the check for the time
  saved by the shorter session setup.

### 4. The SQL Workspace sends no extra statement per run

- WHEN a statement is run in the SQL Workspace THEN the system SHALL NOT send a
  separate `SELECT DATABASE()` unless the statement could have changed the
  current database (`USE`, or a statement the client cannot classify). The
  session's database SHALL still be correct in the status bar, the autocomplete
  and the prompt.
- Where the server tells the client the new database in its reply, the system
  SHALL use that. (Design decides how; see open question 4.)

### 5. Round trips are visible in the log

- `app.log` SHALL show, for each load and each screen change, how many
  statements it sent (`statements=N`), counted by the SQL logging layer, so a
  regression (an action that suddenly sends 9 statements) is visible in the log
  without opening `sql.log`.
- The count SHALL NOT contain any SQL text (`app.log` never has SQL).

### 6. Safety and compatibility

- Every combined read SHALL have a fallback to the separate statements, and a
  test that forces the fallback.
- A server without `performance_schema`, an account without the privilege, and a
  reader, SHALL each show the same screens as today, with the same
  `unavailable` messages where data is not readable.
- No change to the supported-server policy. 5.7 and MariaDB keep working
  best-effort through the fallback.

## Ideas for the design (not requirements; to be decided in `design.md`)

These are candidate techniques the design must compare, with measurements:

1. **One `SELECT` that returns status, variables, and metrics as rows.**
   `UNION ALL` over `performance_schema.global_status`,
   `performance_schema.global_variables` (filtered by name), and
   `information_schema.innodb_metrics`, as `(kind, name, value)` rows. One round
   trip, plain SQL, no connector mode. Needs `performance_schema` (on by default
   from MySQL 5.7 and in Aurora MySQL 8.0). The lock-wait summary can be a
   separate scalar subquery in the same statement or added as rows.
2. **Multiple statements in one request.** The MySQL protocol can send several
   statements in one packet and return several result sets. In
   `mysql-connector-python` this needs the multi-statements client flag and
   `nextset()`; the 9.x API differs from older versions and must be checked
   first. It allows `SHOW GLOBAL STATUS` and the others unchanged, in one round
   trip, but turns on multi-statement mode on the connection (risk: only fixed
   text may ever be sent on it; do it only on the Monitoring connection).
3. **Lower rates for slow-changing data.** Variables and replication change
   rarely. Read them every N ticks, or once per connection plus on demand. This
   is separate from combining and can be done first.
4. **Cache what the server cannot do** (probe results) per connection.
5. **A server-side summary** (a view or stored procedure) is not used: the tool
   installs nothing on the server (`docs/12-security.md`).

## Out of Scope

- Changing the sampling interval choices or the charts.
- Opening fewer connections than three (ADR-0008 stays).
- Compression, connection pooling, or a different transport (the SSH tunnel is
  unchanged).
- The Object Browser and Administration tab loading problems. That is
  `workspace-exit-speed`.
- Installing anything on the server.

## Open Questions

1. **Combined read technique.** Single `UNION ALL` select (idea 1) or
   multi-statement (idea 2)? Proposed: idea 1 first, because it needs no
   connector mode; measure idea 2 only if idea 1 cannot cover the lock-wait
   summary. To be decided in the design with measurements.
2. **Current database without `SELECT DATABASE()`.** Track `USE` and similar in
   the client, or read it from the connection's session-state information?
   Proposed: track it in the client for `USE` and fall back to the query only
   for statements the classifier cannot name.
3. ~~**How to detect "is a replica".**~~ Answered 2026-12-06: use
   `ServerInfo.role` from detection at connect (already shown in the status
   bar). Still open: an Aurora cluster with binary log replication enabled.

## Decisions

| Date | Decision |
|---|---|
| 2026-12-06 | Replication is sampled with the other Monitoring graphs, but only when the server is a replica or has replicas; otherwise no replication statement is sent. |
| 2026-12-06 | The binary log, replica status, and replica list statements are chosen from the server version (8.0.x and older: `MASTER STATUS`, `REPLICA STATUS` from 8.0.22 else `SLAVE STATUS`, `SLAVE HOSTS`; later versions: `BINARY LOG STATUS`, `REPLICAS`). Only one is sent; no fallback by failing. |
| 2026-12-06 | No parallel connect. Connections open in sequence as today. |
| 2026-12-06 | "Is a replica" comes from `ServerInfo.role` (set at connect, shown in the status bar); no new probe. |
| 2026-12-06 | The Aurora test can be repeated on request: the user starts it when asked, with `--log-level debug`. |
