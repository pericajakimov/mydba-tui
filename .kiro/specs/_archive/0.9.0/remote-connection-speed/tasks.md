# Remote Connection Speed Tasks

Status: Done, 2026-12-07 (confirmed by the user; 883 tests)

Spec: `requirements.md` (stories 1 to 6), `design.md` (all open questions answered
2026-12-07), ADR MDBA-0030, rule in `docs/16-coding-standards.md` (SQL Round
Trips).

Execution plan: Kiro implements tasks 1 to 3, then stops for the Aurora session
(task 4, you). Tasks 5 to 10 follow in one run, ticking each box, then Kiro runs
`make format lint typecheck test`. You run `make all` and try the app locally and
on Aurora (task 11, `--log-level debug`). After you confirm, Kiro does task 12
(docs) and proposes one commit message in the format of
`.kiro/steering/workflow.md`. If a task turns out larger than expected, Kiro
stops at that boundary and reports.

Use the Makefile for everything: `make lint`, `make typecheck`, `make test`.

Rules for every task:
- Fewest round trips, preferably one (`docs/16-coding-standards.md`). Every
  combined read has a fallback to separate statements and a test that forces it.
- No multi-statement mode. No user text is ever combined with the tool's own
  statements.
- Every use of a connection holds its guard; the UI thread sends no statement.
- No SQL text, row data, or password reaches `app.log`. `sql.log` keeps one line
  per statement that reaches the server, with its source name.
- What the screens show stays the same: same numbers, columns, and messages.
- Do not add private attributes with names Textual uses (`_running`, `_loading`
  on screens); do not import `mydba_tui.logging` from `config/` modules; no new
  timer, worker, or DB access path without the connection guard.
- Timing tests that assert elapsed time flake under suite load; assert statement
  counts, not seconds.
- Run `make test` after each task.

## Tasks

- [x] 1. Aurora probe script (design section 11, read-only)
  - `scripts/probe_round_trips.py`: connects with a stored profile through the
    app's own `connect()` (SSH tunnel included), changes nothing on the server,
    prints the items in design section 11 (`performance_schema`, tick select
    and its parts, detection select, `SHOW GLOBAL STATUS`, one-statement `SET SESSION`,
    replication statements), 10 runs each, median and worst.
  - Takes the profile name as argument (one endpoint per profile, ADR-0006: run it
    once per endpoint, writer and reader); prints
    errors with number and text, never passwords.
  - A short usage note at the top of the script and in `docs/18-developer-guide.md`.

- [x] 2. Version-based replication syntax (story 1, design section 9)
  - `server/syntax.py`: `ReplicationSyntax` and `replication_syntax(version,
    vendor)`; MySQL, Percona, Aurora: `REPLICA STATUS` and `REPLICAS` from
    8.0.22, `BINARY LOG STATUS` from 8.2.0; MariaDB: the `SLAVE` and `MASTER`
    forms; unparseable version: the newest form, with one self-heal on error
    1064.
  - `services/replication.py`: take the syntax as an argument; one statement
    for the binary log status (no `SHOW BINARY LOG STATUS` then `SHOW MASTER
    STATUS`); a `scope` argument (`"all"` or `"channels"`).
  - Tests: one per version rule (5.7, 8.0.21, 8.0.22, 8.1, 8.2, 8.4, 9.x,
    Percona, Aurora v2 and v3, MariaDB, unparseable); a fake connection records
    that only one binary log statement is sent.

- [x] 3. Statement count in `app.log` (story 5, design section 8)
  - `logging/sql_log.py`: thread-local counter incremented in `log_sql`.
  - `logging/timing.py`: `timed()` and `worker_span()` add ` statements=N` to
    the summary line; `log_load` takes an optional `statements`; callers that
    pass nothing keep the old text.
  - Tests: `timed` around two fake `log_sql` calls gives `statements=2`; the
    line never contains SQL text.

- [x] 4. Aurora session (you)
  - Run the probe from task 1 on the writer and, if available, a reader. Paste
    the output, or leave it under `.agents/` and tell Kiro where.
  - Kiro records the numbers in `design.md` and confirms or changes the
    expected values in tasks 5 to 7 (tick about 0.7 s, detection 1 statement).
  - Decision point: if the tick select cannot run on Aurora, the `reduced`
    reader is the real path there; Kiro reports this before task 5.

- [x] 5. Tick reader (story 1, design section 4)
  - `sql/monitoring/tick.sql` (the select in 4.2; `SHOW GLOBAL STATUS` stays a
    separate statement),
    `TickData`, `TickReader` (`combined`, `reduced`), `TickCapabilities` on
    `ConnectionResult` (reset on reconnect).
  - Structural errors mark the combined read
    unsupported for the connection, logged once at INFO; other errors fall back
    for that tick only; a lost connection is raised.
  - `fetch_snapshot` builds `Snapshot` from `TickData`.
  - Tests: fake connection counts statements (tick = 2 combined, 3 reduced);
    values equal between combined and reduced on the same fake data; every
    fallback branch forced; `Com_*` comes from `SHOW GLOBAL STATUS` in both readers; `COUNT(*)` of
    lock waits equals the rows of `lock_waits.sql` on the same data.

- [x] 6. Replication in the tick (story 1, design 4.4)
  - Sampler reads replication only when `ServerInfo.replica_channels > 0`: the
    replica variables join the tick select, plus one replica status statement
    in the version form. Check whether the Monitoring Replication view shows
    busy workers; if not, the tick does not send the workers query.
  - Other servers send no replication statement and record no replication data
    (the tab keeps its note).
  - Tests: statement count per tick (2 for standalone, primary, reader, writer;
    3 for a replica, 4 if workers are needed); the lag series is unchanged.

- [x] 7. Server detection in one statement (story 2, design section 5)
  - `sql/server/detection.sql`: the select with `performance_schema.global_variables`
    rows, session facts, `replica_channels`, and `replica_hosts`. Role from the
    rows; `ServerInfo` gets `lower_case_names`, `replica_channels`,
    `replica_hosts`, `syntax`, `detection_mode`.
  - Fallback on a structural error: the 3-statement form (design section 5).
  - Review the Administration views that send more than one statement
    (Replication, InnoDB Status) and apply the same technique or the cached
    syntax where statements are independent; the Replication tab keeps `SHOW
    REPLICAS` for `Server_Id` and `Port`.
  - Tests: `ServerInfo` is identical to the old result for fake data of each
    vendor (Oracle, Percona, PXC, Aurora writer and reader, MariaDB, replica,
    primary); statement count 1 (3 to 4 in the fallback); each fallback forced.

- [x] 8. Session setup in one statement (story 3, design section 6)
  - `apply_tool_limits` sends one `SET SESSION a = .., b = .., c = ..`; on any
    error it repeats the variables one by one and logs the failed names once.
  - Tests: statement count 1; a fake server without `max_execution_time` gives
    1 + 3 statements and the other two variables are set.

- [x] 9. SQL Workspace database tracking (story 4, design section 7)
  - `workspace/session_state.py`: `database_effect(statement, current,
    lower_case)`; `_execute_statements` applies it after a successful statement;
    `_read_workspace_database` runs only for unknown effects.
  - Tests: a table of statement kinds (`SELECT`, `USE x`, `` USE `x` ``,
    `DROP DATABASE`, `CALL`, unparseable); the name is lowercased when
    `lower_case_names` is 1 or 2; a failed `USE` changes nothing; a batch of
    plain statements sends no `SELECT DATABASE()`; a reconnect resets from
    detection.

- [x] 10. Check the numbers locally
  - Kiro runs `make format lint typecheck test` and reports the statement
    counts of the new tests. Kiro does not run `make run`.
  - Done 2026-12-07: 883 tests pass. End-to-end through the real code paths
    (connect, detect, two ticks, Administration Replication and InnoDB Status),
    measured locally and on Aurora (design 11.2).

- [x] 11. Try it (you)
  - `make all` against the local server: Monitoring graphs and Replication
    sub-tab look the same, the status bar shows the same role, `USE` in the
    Workspace updates the status bar and autocomplete.
  - Run against Aurora with `--log-level debug`: connect, open Monitoring, run a
    few statements in the Workspace. Compare `statements=N` and
    `monitoring.tick` ms with `design.md` section 1, and the `sql.log` lines.

- [x] 12. Docs and commit message
  - `docs/10-monitoring.md`, `docs/07-administration.md`, `docs/02-architecture.md`,
    `docs/12-security.md`, `docs/18-developer-guide.md`, `README.md`,
    `ROADMAP.md`, `CHANGELOG.md`, `docs/21-project-status.md` (Active Spec and
    Completed Specs). MDBA-0030 and the SQL Round Trips rule are already in
    `docs/17-decision-log.md` and `docs/16-coding-standards.md`; update them
    if the Aurora numbers change the design.
  - Kiro proposes one commit message in the format of
    `.kiro/steering/workflow.md`. Kiro does not commit.
