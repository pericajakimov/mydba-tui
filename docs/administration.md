# Administration

## Purpose

The Administration module provides quick access to operational information required for day-to-day database administration.

Its objective is to replace the repetitive execution of common administrative SQL statements with a structured, keyboard-driven interface while remaining completely transparent about the SQL executed.

The Administration module focuses on operational visibility rather than configuration management.

---

# Design Goals

The Administration module should:

- Provide immediate access to operational information.
- Eliminate repetitive administrative queries.
- Present information in a consistent format.
- Support fast filtering.
- Avoid unnecessary complexity.
- Remain responsive on busy production systems.

---

# Available Sections

The Administration module contains the following sections:

- Process List
- Users
- Replication
- Performance
- Variables
- Status
- Locks
- Transactions
- Connections
- Metadata Locks
- InnoDB Status

Additional sections may be introduced in future versions.

---

# Process List

The Process List provides a live view of active MySQL sessions. It is the first
Administration section and is reached from the Object Browser with the `A` key.

## Query source

The query is chosen based on the detected server so the columns are consistent
across backends:

- MySQL family (Oracle MySQL, Percona, PXC, Aurora) 8.0+ → `performance_schema.processlist`
- MariaDB (best-effort) → `information_schema.PROCESSLIST`
- Anything else (MySQL 5.7 and earlier, best-effort) → `SHOW FULL PROCESSLIST`

On the `performance_schema` path the client program name is sourced from
`performance_schema.session_connect_attrs` (`program_name`), the same way MySQL
Workbench does it. On the other paths the Program column is empty. mydba's own
connections report `program_name = mydba [sql workspace]`, `mydba [tui]`, or
`mydba [monitoring]`, so the tool identifies itself here (see Own sessions below).

All statements mydba runs internally are tagged with a `/* mydba */` marker in
their text, making them easy to spot in the Info column; queries you run from
the SQL Workspace are sent exactly as written, without any tag.

## Columns

Id, User, Host, db, Command, Time, State, Program, Info.

- Host is shown as the IP/hostname only; the client source port is stripped.
- Time is shown as raw seconds in the table (compact and sortable).
- State and Info are truncated in the table; the full values appear in the
  detail view and when opened in the SQL Workspace.

## Live view and refresh

The Process List loads its data once when the tab is opened and then stays
still — it does not poll the server on its own. Live updates are opt-in: press
`L` to start refreshing on an interval and `L` again to stop. `R` refreshes
once at any time, and `I` cycles the refresh interval through a fixed set of
choices (5, 10, 30, 60 seconds; the choice is shared by every live tab and
persisted to `refresh_interval`). While live, the cursor position is preserved
across refreshes by session id, and the info line shows the live state and
interval. Only the visible tab queries the server: opening Administration loads the first tab only, and every other tab (and Performance sub-tab) loads the first time it is shown. A load that was queued for a tab you have already left is skipped, and runs when you come back to it. Every load (first load, `R`, live refresh) runs on a background thread over the Monitoring connection, so it never blocks the interface; detail dialogs (session, transaction, lock, user, statement, breakdown) open at once with a loading line and fill in from a worker thread over the UI connection; kills also run on a worker, then the view refreshes.

## Filtering

Filtering is immediate and operates on the currently displayed data (no query
is rerun). The filter matches across User, Host, db, Command, State, Program,
and Info. A separate toggle hides sleeping (`Command = Sleep`) connections.

## Session detail

Activating a session (`Enter`) opens a detail view showing every field in full
(including the complete, untruncated State) plus the syntax-highlighted query
when the session has one.

## Terminating sessions

A selected session's running query can be terminated with `KILL QUERY` (`Q`),
or the whole session with `KILL` (`K`). Both require confirmation. `K` kills the
connection on every tab that has a kill action (Process List, Transactions, and
the blocking connection on InnoDB Locks and Metadata Locks); `Q` exists only on
the Process List. `H` hides sleeping sessions and `T` sends the selected
statement to the SQL Workspace.

- The tool's own UI and Monitoring sessions cannot be killed.
- `KILL QUERY` on your own SQL Workspace session is allowed (it cancels the
  running statement; `F9` in the SQL Workspace does the same; `Q` is the key) and says so in the
  confirmation.
- `KILL` on your own SQL Workspace session is allowed with a strong
  confirmation: it ends your SQL session, rolls back an open transaction, and
  loses session settings and temporary tables.

## Own sessions

`mydba` marks its own three sessions so you never confuse them with
application sessions. Every session gets an icon in its own narrow column (so
the ID columns stay aligned): an orange `▶` for your SQL Workspace session, an
orange `◆` for the UI and Monitoring sessions, and a gray `●` for any other
session, with a legend in the info line. The Program column reads
`mydba [sql workspace]`, `mydba [tui]`, or `mydba [monitoring]`. The
detail view says which one it is ("your SQL Workspace session", "mydba UI
session", "mydba Monitoring session"). The same marks appear in Transactions,
InnoDB Locks, and Metadata Locks (one icon column in front of each session ID).
The icons use
the session IDs the app knows, so they work even when the Program column is
empty.

## Open in SQL Workspace

A selected session's query can be sent to the SQL Workspace (`W`) for
examination and EXPLAIN. The query is prefixed with a comment block describing
the session (connection id, user, host, db, command, time — with a
human-readable duration — state, and program). If the editor already has
content the query is appended; otherwise it replaces the empty editor.

## Keybindings

| Key | Action |
|-----|--------|
| R | Refresh now |
| L | Start / stop live updates |
| I | Cycle the refresh interval |
| S | Toggle hiding sleeping connections |
| / | Filter (Enter keeps, Esc clears) |
| Enter | Session detail |
| K | Kill query |
| Shift+K | Kill connection |
| W | Open query in SQL Workspace |
| Esc | Back to Object Browser |

The goal is to quickly identify problematic sessions without writing custom queries.

---

# Users

The Users section lists MySQL accounts, each assigned to a logical group, with
detailed grants shown on demand. It is a manual-refresh Administration tab
(placed after Metadata Locks); accounts change rarely, so there is no
auto-refresh.

## SQL-driven grouping

The grouping is defined entirely in `sql/admin/users.sql`, not in application
code. A CASE expression over `mysql.user` (and correlated subqueries against
`mysql.db` for schema-level privileges) assigns each account a group, and an
outer query maps each group name to a colour. Anyone can edit this file to
change the rules, add groups, or recolour them — the application only renders
the result.

The default rules classify accounts into (first match wins):

- **System Users** — reserved server accounts (`root`, `mysql.sys`, etc.)
- **Admin Users** — global SUPER, or global CREATE + ALTER + DROP
- **Personal Users** — the username contains a dot (e.g. `name.surname`)
- **Application Users** — CREATE + ALTER + DROP on at least one schema (checked
  before read-only so an app account with extra SELECT grants stays here)
- **Monitoring Users** — global PROCESS (checked before Replication, since a
  monitoring account often also holds replication privileges)
- **Replication Users** — global REPLICATION SLAVE or REPLICATION CLIENT
- **Read-Only Users** — global SELECT, or schema-level SELECT with no writes
- **Special Purpose Users** — anything else

## Presentation

Columns: Group, User, Host, Locked, Password Expired, Password Changed, Auth
Plugin. Rows are ordered by group, then user, then host, and the group name is
colour-coded (colours come from the SQL, with an automatic palette fallback).

- Filtering (`/`) matches across group, user, host, and auth plugin; `Esc`
  clears. Refresh (`r`) reloads on demand.
- `Enter` opens a detail view with the account summary and its grants, fetched
  on demand with `SHOW GRANTS` (the one place per-account grant detail is run). The dialog opens at once with a loading line; the grants arrive from a worker thread.

---

# Replication

Replication has one place: this section. It is a read-only, role- and vendor-aware
cockpit for everything about replication on the connected server: a health verdict
over all channels, a lag graph with one line per channel, findings that name what is
wrong, one tab per channel, the clients that read the binary log, the binary logs,
GTID state, and Galera/PXC cluster state. It is the last Administration tab. (The
Monitoring dashboard has no Replication sub-tab any more.) Help: `F1`, topics
`administration/replication` and `administration/replication-channel`.

A server can play several roles at once (a PXC node that is also an async
replica, or a mid-chain host that is both a replica and a primary), so each
block is shown only when it applies. A plain standalone server shows a simple
"standalone" verdict and "No replication configured on this server."

## Layout

A banner (the verdict) and a live status line stay above the sub-tabs, so the
verdict is always visible. The sub-tabs are:

- **General**: the graph with its legend, Facts to look at, the channel summary
  table, Replication Clients, Binary Logs, the server GTID block, Galera/PXC.
- One sub-tab per channel, `channel: <name>` (`channel: default` for the unnamed
  channel; a name over 24 characters is cut in the label). The label has the colour
  of the channel in the graph and the legend.

Tabs follow the channels: when a load shows a new channel its tab is added, when a
channel is gone its tab is removed. The active tab and the scroll position of each
tab are kept across loads and live updates. Each tab scrolls on its own (arrow keys,
`Page Up`, `Page Down`, `Home`, `End`); `Tab` moves focus.

## Health verdict

A colored banner summarises the overall state over all channels, computed in Python
from the gathered fields (worst state wins): BROKEN (a stopped/errored thread, names
the channel and "+N more broken") → LAGGING (a running replica at or over the lag
limit, names the worst channel) → HEALTHY (for example "2 channels running, worst lag
3s") → GALERA (synced cluster) → PRIMARY ("N replication clients") → STANDALONE. A
channel with a configured delay counts as healthy.

## Facts to look at

Findings that name the channel, the worker or the `user@host`. Level order is errors,
warnings, information; the title is orange with findings and green without.

| Finding | Level | Rule |
|---|---|---|
| Stopped threads | error | IO or SQL thread not `Yes` (`Connecting` is told apart) |
| Errors | error | Last IO or SQL error, connection, coordinator or worker error, with errno, message, worker id and time |
| Lagging channels | warning | `Seconds_Behind` at or over **30 s plus the channel's `SQL_Delay`** |
| Lag not known | warning | Both threads run and the lag is `NULL` |
| Backlog not applied | warning | Retrieved and not applied bytes at or over **512 MB** |
| Relay log size | warning | Relay log space at or over **4 GB** |
| Delayed channels | information | `SQL_Delay` above 0, with the remaining delay |
| Clients without encryption / compression | information | A remote client known to read the binary log without TLS or compression |

The limits are constants in `services/replication_findings.py` (no setting before
the settings editor). A delayed channel is information, not a fault: only the lag
beyond its delay counts. A client whose encryption or compression is not known is
never listed, and a client from the server itself (`socket`, `localhost`,
`127.0.0.1`, `::1`) is never listed. Each kind is cut at 20 lines with "N more not
listed".

## Replication graph

A braille line chart (drawn without any external charting dependency), 10 rows high,
the same size and rules in General (one line per channel, with a legend of the
latest value per channel) and in every channel tab (that channel only, its own
scale).

- **Fixed time window.** `window = dot columns × refresh interval`, for example 100
  dot columns at 5 s are 500 s. It is computed from the chart width and the interval
  and recomputed only when the chart is resized or `I` changes the interval; a new
  sample never changes it. Labels: `-<window>` (for example `-8m 20s`) at the left and
  `now` at the right.
- **Samples are placed by time**: the newest at the right edge, older ones to the left
  by their age, one dot column per interval. Two samples in one column: the newest is
  drawn. Neighbouring samples are joined when they are at most 1.5 intervals apart; a
  longer pause (live updates off, `R` by hand, a lost connection) is a gap. After an
  interval change the older samples keep their times.
- **`NULL` lag is a gap**, not a line at 0.
- **Equal lines:** when several channels have the same value at the same place, only
  the first in legend order is visible (the highest value owns a shared cell, ties go
  to legend order). The legend and the summary table have the exact values and each
  channel has its own graph.
- **Y axis:** ends at 40 s and grows in steps of 40 s (80 s, 120 s, ...); it shrinks
  when the high values leave the window. One dot is about one second.
- **The graph fills only while live updates are on (`L`), or on `R`.** There is no
  background sampling. At most 1000 samples are kept; a new connection or a lost
  connection clears them.
- Every chart is drawn at full size at once and redrawn on a resize; a chart in a
  hidden channel tab draws when its tab is shown.
- The braille look of a line ("two dots, a space") is how a terminal font draws braille
  glyphs. It is accepted; a terminal app cannot ship its own font.

## Channels (General)

One row per channel: `Channel` (in its colour), `IO` and `SQL` (green for `Yes`, red
otherwise), `Lag` with the channel's own trend arrow, `Source` (host:port), `Delay`,
`Workers` (`busy/total`) and `Last error` (cut at 40 characters on the screen, whole
in the copy). An empty channel name shows as `(default)`.

## Channel tab

Its graph, then blocks; a row without a value is left out:

- **Source**: IO and SQL state, lag with a trend arrow, host, port, user, UUID, server
  id, connection state, SSL with TLS version and cipher, compression, heartbeat,
  retry, `GTID only`.
- **Position**: source log read and applied, `Unapplied` bytes (retrieved, not
  applied, when both positions are on the same source file), relay log file and
  position, relay log size (sum of all relay logs on disk), auto-position.
- **Applier**: SQL running state, applier and coordinator state, single-threaded or the
  worker count and type, busy workers, and a workers table (worker, state, applying or
  last applied GTID, time, apply time, error). At most 8 workers per channel are shown,
  errors and busy ones first; "N more workers not listed" says what was cut.
- **Delay**: only with a configured delay: the delay and what remains.
- **Last transaction**: last applied, `Applied after commit` (commit on the source to
  the end of the apply here), last queued only when it differs, queueing now.
- **Errors**: IO, SQL, connection, coordinator and worker errors, with the time.
- **Filters**: filter name and rule (from `performance_schema`, or the `Replicate_*`
  columns of the status when the table is not readable).
- **GTID retrieved**: the GTID set this channel has fetched.

## Replication Clients

Everything that reads this server's binary log: replicas, CDC tools, `mysqlbinlog`.
It comes from the `performance_schema` thread list (threads whose command is
`Binlog Dump` or `Binlog Dump GTID`), not from `SHOW REPLICAS`, so it also lists
clients that never register as replicas. A summary line says how many clients, how
many stream by GTID or by position, how many are encrypted and compressed.

| Column | Meaning |
|---|---|
| Host, User | Peer host (`socket` for a socket) and account |
| Streaming | `GTID` or `position` |
| Open for | Time open (`12m 05s`; the copy adds the seconds) |
| Encrypted | TLS version (and cipher when there is room), `no`, or `?` when unknown |
| Compressed | Algorithm, `yes`, `no`, or `?` |
| Sent, Rate | Bytes sent (the copy adds the exact count) and the rate between two loads (a dash on the first load) |
| State | Dump thread state |
| MySQL replica | Server id and UUID when matched with `SHOW REPLICAS`, else a dim `-` |

Encryption, compression and bytes come from `performance_schema.status_by_thread`
for the dump threads only (`Ssl_version`, `Compression`, `Compression_algorithm`,
`Bytes_sent`); when that read fails the columns say "unknown", never "no". The
match with `SHOW REPLICAS` pairs a client and a row with the same non-empty host when
both are unique, then one client and one row that are left over. With more than one
left over nothing is marked (a wrong mark is worse than none). The list needs an
account that can see all threads.

## Binary Logs

The local host's binary logs (a replica may write its own binlogs for chained
replication, so this is deliberately not called "primary"): current binlog file
and position, format, row image, row metadata, and the binary-log count with
total size.

## GTID

GTID mode with the server `Executed` and `Purged` sets. Every UUID entry is its own
line at the same indent so the ranges line up; a long range text wraps under the first
range; a GTID tag stays inside the ranges. The set a channel has retrieved is in the
channel tab.

## Cluster (Galera / PXC)

For a wsrep node: cluster name, status, local state (colored by synced), node
count, and flow-control pause fraction. The wsrep status counters are queried
only when the server is actually a cluster node.

## Efficient data collection

One load runs on a worker over the Monitoring connection (never on the UI thread),
one statement at a time, all read-only (`SHOW` and `SELECT`). The scalar global
variables are read in a single batched `SHOW GLOBAL VARIABLES WHERE
Variable_name IN (...)`. Statements, in order:

| Statement | When |
|---|---|
| `SHOW GLOBAL VARIABLES WHERE ...` | always |
| `SHOW REPLICA STATUS` | always (one row per channel) |
| `sql/admin/replication_channels.sql` (connection, applier, coordinator, one row per channel) | at least one channel |
| `sql/admin/replication_workers.sql` (at most 256 rows) | at least one channel |
| `sql/admin/replication_filters.sql` | a `Replicate_*` column is not empty |
| `SHOW BINARY LOG STATUS`, `SHOW BINARY LOGS` | always |
| `sql/admin/replication_clients.sql` | always |
| `sql/admin/replication_client_status.sql` | at least one client |
| `SHOW REPLICAS` | at least one client |
| `SHOW GLOBAL STATUS WHERE ...` (wsrep) | Galera node only |

That is 7 statements for a replica with channels and no client, 7 for a source with
clients, and 5 for a standalone server. Statements are tagged, written to the SQL log,
and best-effort: a missing privilege or table hides only its part (a lost connection
is raised). If the channel statement fails with a missing column or table (MySQL 5.7,
MariaDB), a form without the 8.0 columns is used and remembered for the connection; if
the client status read fails it is not sent again. Legacy column names of
`SHOW SLAVE STATUS` (`Slave_IO_Running`, `Master_Host`, ...) are mapped. Older servers
and MariaDB are best effort and were not tested on a real server.

The statement forms come from the server version, and only that one form is
sent (never a form that is expected to fail): `SHOW REPLICA STATUS` and
`SHOW REPLICAS` from MySQL 8.0.22 (`SHOW SLAVE STATUS` and `SHOW SLAVE HOSTS`
before, and on MariaDB), `SHOW BINARY LOG STATUS` from 8.2.0 (`SHOW MASTER
STATUS` before, on Aurora MySQL 3, and on MariaDB).

## Live updates

Like the other operational tabs, Replication loads once when opened and does
not poll on its own. Press `L` to start live updates (each load adds a dot to the
graph), `L` again to stop, `R` to refresh once (also adds a dot), and `I` to cycle
the refresh interval (which changes the graph window). A status line under the banner
shows whether live updates are on and at what interval.

## Keybindings

| Key | Action |
|-----|--------|
| R | Refresh now |
| L | Start / stop live updates |
| I | Cycle the refresh interval |
| G | Copy the whole report (verdict, General, every channel) |
| F | Save the same text to a file |
| F1 | Help |
| Arrow keys, Page Up, Page Down, Home, End | Scroll the focused tab |
| Tab | Move focus |
| Esc | Back to Object Browser |

`R`, `L`, `I`, `G` and `F` work from any sub-tab. This section is read-only. Actions
that change replication (start/stop, reset, skip) are intentionally left to the SQL
Workspace.

---

# Performance

The Performance section is a read-only cockpit over the MySQL `sys` schema — the
set of diagnostic views that package raw performance_schema data into the
questions a DBA actually asks during an incident ("what's slow, who's driving
load, where's the I/O, which indexes are wasted"). It is a parent tab that hosts
a family of sub-tabs, each a summary grid whose rows drill down into related
breakdown views.

## Summary grid and drill-down

Every sub-tab shows a `sys` summary view as a sortable, filterable grid (the
same live machinery as the other tabs: loads once, opt-in live updates with
`L`, interval with `I`, manual refresh with `R`, filter with `/`). Pressing
`Enter` on a row opens a drill-down detail keyed to that row — the sys schema's
"summary + `_by_*` breakdowns" design surfaced directly. Each breakdown is shown
as a sub-tab inside the detail modal.

## Sub-tabs

- **Top Queries** — `sys.statement_analysis`: normalized statement digests by
  total latency (executions, avg/max latency, rows examined, tmp tables, full
  scans). The statement is highlighted as SQL, on one line, cut to about 60
  characters. `Enter` shows the full normalized statement and a captured sample;
  `W` sends it to the SQL Workspace to EXPLAIN.
- **Users** — `sys.user_summary`: per-user activity. `Enter` drills into
  statement latency, statement types, stages, and file I/O (by total and by
  type) for that user.
- **Hosts** — `sys.host_summary`: the same breakdowns grouped by client host.
- **Waits** — `sys.waits_global_by_latency`: global wait events by latency.
  `Enter` breaks a wait event down by user and by host.
- **I/O** — `sys.io_global_by_file_by_bytes`: file I/O hotspots. `Enter` shows
  the server-global I/O by wait type and by thread as context.
- **Tables** — `sys.schema_table_statistics`: per-table access statistics.
  `Enter` shows that table's index statistics and its InnoDB buffer-pool
  footprint.
- **Indexes** — `sys.schema_unused_indexes`: indexes with no recorded use
  (removal candidates). `Enter` lists redundant indexes, each with a
  ready-to-run `DROP INDEX` statement.
- **Full Scans** — `sys.statements_with_full_table_scans`: statements that
  scanned without an index. Same highlighted statement, digest drill-down and
  `W` as Top Queries.
- **Memory** — `sys.memory_global_by_current_bytes`: current memory by
  allocation type. `Enter` shows current memory by user and by thread.

## Availability

The Performance tab depends on the `sys` schema and performance_schema. Both are
present and enabled by default on the supported MySQL 8.0+ family, Percona, and
Aurora. On MariaDB or MySQL 5.7 (best-effort targets, see MDBA-0024; MariaDB has
no `sys` schema), or when a required view, privilege, or performance_schema
consumer/instrument is missing, the affected grid shows an "unavailable" row and
the server's error with a hint (for example "The sys schema is not installed or
not visible to this user.") instead of data. Drill-down modals show the same
message per sub-tab. Nothing crashes.

## Read-only

Like the rest of Administration, this section only reads. Actionable follow-ups
— running `EXPLAIN`, dropping a redundant index — are done by sending the
statement to the SQL Workspace (`W` on the digest tabs) rather than executing
anything here.

## Keybindings

| Key | Action |
|-----|--------|
| R | Refresh now |
| L | Start / stop live updates |
| I | Cycle the refresh interval |
| / | Filter (Enter keeps, Esc clears) |
| Enter | Row drill-down detail |
| W | Open statement in SQL Workspace (Top Queries, Full Scans) |
| Esc | Back to Object Browser |

---

# Variables

The Variables section provides access to MySQL global variables. It is a tab in
the Administration screen, reached from the Object Browser with `A`.

It lists all global variables (from `SHOW GLOBAL VARIABLES`) as a Variable/Value
table, sorted by name.

- Filtering (`/`) is immediate and matches across both the variable name and
  its value. `Esc` clears the filter.
- Refresh (`r`) reloads on demand; variables rarely change, so there is no
  auto-refresh.
- Long values are truncated in the table; `Enter` opens the full value.

> A "non-default only" view (showing just variables that differ from server
> defaults) was considered but deferred: MySQL exposes no reliable catalog of
> per-version, per-vendor defaults, so such a view cannot be computed
> accurately. Strong filtering covers the common need to locate a variable.

---

# Status

The Status section provides access to global status counters. It is a tab in
the Administration screen and shares the same key/value presentation as the
Variables tab.

It lists all global status counters (from `SHOW GLOBAL STATUS`) as a
Name/Value table, sorted by name.

- Filtering (`/`) is immediate and matches across both the counter name and its
  value. `Esc` clears the filter.
- Refresh (`r`) reloads on demand. Unlike Variables, Status also reloads each
  time the tab is shown, since counters change over time.
- `Enter` opens the full value of the selected counter.

This section belongs to operational information rather than configuration.

---

# InnoDB Locks

The InnoDB Locks section surfaces InnoDB row-lock contention — which session is
blocked and which session is blocking it — sourced from the sys schema
(`sys.innodb_lock_waits`), enriched with user/host from the process list. It is
a live Administration tab, placed after Transactions.

Columns: Wait Age, Locked Table, Waiting PID, Waiting User, Waiting Mode,
Waiting Query, Blocking PID, Blocking User, Blocking Mode, Blocking Query. Rows
are sorted with the longest-waiting first. The lock mode is shown as InnoDB's
short code in the table (e.g. `X`, `X,GAP`).

Like the other live views, it loads once and supports opt-in live updates
(`L` starts/stops, `I` cycles the interval, `R` refreshes now) and filtering
(`/`, matching users, table, lock modes, and queries).

Actions:

- `Enter` opens a detail view showing the waiting and blocking sessions in
  full, with their queries highlighted and their lock modes explained (e.g.
  `X,REC_NOT_GAP (Exclusive, record only (no gap))`). A blocking session that
  has gone idle reports no current query (a known InnoDB limitation), so the
  detail view also shows the blocking session's recent statement history from
  performance_schema — revealing what it ran to acquire the lock.
- `k` kills the blocking connection to release the wait (with confirmation; the
  tool's own UI and Monitoring sessions are refused, see Own sessions).

The healthy default is an empty list (nothing blocked). The section relies on
the sys schema; where it is unavailable (an uninstalled sys schema, a missing
privilege, or MariaDB) the table shows a single "unavailable" row with the
reason instead of an empty list.

The objective is to quickly identify blocking situations without reading raw
metadata tables.

---

# Transactions

The Transactions section provides visibility into active InnoDB transactions.
It is a live Administration tab (after Connections), sourced from
`information_schema.innodb_trx` joined to the process list for each
transaction's user, host, and database.

Columns: Trx ID, Conn ID, User, Host (IP), DB, State, Age (human-readable),
Rows Locked, and Query. Rows are sorted with the longest-running transactions
first, so stuck or slow transactions surface at the top.

Like the other live views, it loads once and supports opt-in live updates
(`L` starts/stops, `I` cycles the interval, `R` refreshes now) and filtering
(`/`, matching user, host, db, state, and query).

Actions:

- `Enter` opens a detail view with every field in full plus the transaction's
  statement history (see below).
- `w` opens the transaction's query in the SQL Workspace with a metadata header.
- `k` kills the connection holding the transaction (with confirmation; the
  tool's own UI and Monitoring sessions are refused, see Own sessions).

## Current statement, statement history, and rows locked

`innodb_trx.trx_query` only reflects the statement a transaction is *currently*
executing. A transaction that has run some statements and is now waiting for
COMMIT (idle in transaction) reports no current query. To make such
transactions understandable, the detail view also shows the connection's recent
**statement history** from `performance_schema.events_statements_history`
(most recent first, with timings). If the history cannot be read (for example
no access to performance_schema) the detail view shows the error and its
reason. A disabled `events_statements_history` consumer returns no rows, so it
reads as "No recent statements" (telling the two apart would need an extra
query).

`Rows Locked` is InnoDB's approximate count (`trx_rows_locked`) and includes
index and gap locks, so it can exceed the number of rows in the table; it is
labeled as an estimate.

The purpose is to help identify long-running or problematic transactions.

---

# Connections

The Connections section presents connection statistics grouped by User and
Client Host. It is the second Administration tab, right after the Process List,
and is derived from the same live session data (the process list is aggregated
in memory by `(user, host)`).

The client host is displayed as the IP address without the client port, so all
connections from the same source collapse into one group regardless of client
port. For each group the number of active connections is shown, sorted with the
heaviest sources first.

Like the Process List, it is a live-capable view:

- Loads once; opt-in live updates with `L` (start/stop), `I` cycles the
  interval, and `R` refreshes now.
- Filtering (`/`) matches across User and Host; `Esc` clears.

Only the visible tab queries the server; background tabs do not refresh.

The purpose is to quickly understand connection distribution across
applications and users.

---

# Metadata Locks

The Metadata Locks section surfaces table metadata-lock (MDL) contention — the
classic "Waiting for table metadata lock" case, e.g. an `ALTER TABLE` blocked
by an open transaction that still holds a shared lock on the table. It is
sourced from the sys schema (`sys.schema_table_lock_waits`) and placed after the
InnoDB Locks tab.

Columns: Wait Age, Object, Waiting PID, Waiting Account, Waiting Lock, Waiting
Query, Blocking PID, Blocking Account, Blocking Lock. Rows are sorted
longest-waiting first.

Like the other live views it loads once and supports opt-in live updates
(`L` starts/stops, `I` cycles the interval, `R` refreshes now) and filtering
(`/`, matching accounts, object, lock types, and queries).

Actions:

- `Enter` opens a detail view with the waiting and blocking sessions, the lock
  types explained in full (e.g. `EXCLUSIVE (Exclusive)`), and — because the MDL
  view carries no blocking query — the blocking session's recent statement
  history from performance_schema (which reveals what it ran to hold the lock).
- `k` kills the blocking connection to release the wait (with confirmation; the
  tool's own UI and Monitoring sessions are refused, see Own sessions).

The section relies on the sys schema. Where it is unavailable (an uninstalled
sys schema, a missing privilege, or MariaDB) the table shows a single
"unavailable" row with the reason, so it cannot be mistaken for the healthy
default, which is an empty list (nothing blocked).

---

# InnoDB Status

The InnoDB Status section provides a concise operational summary rather than the
complete `SHOW ENGINE INNODB STATUS` output. It is a read-only, non-tabular
cockpit placed after the Metadata Locks tab.

It shows three things, each with its own message when it cannot be read. The
history list length, the deadlock counter, and the transaction summary are one
select (`sql/admin/innodb_status_counters.sql`), and `SHOW ENGINE INNODB STATUS`
is the second statement. Without the PROCESS privilege the select fails, each
part is then read on its own (so the messages stay the same), and the select is
not tried again on that connection.

- **History List Length** (purge lag). Read from
  `information_schema.innodb_metrics` (`trx_rseg_history_len`); when that
  counter is not readable, the `History list length` line of
  `SHOW ENGINE INNODB STATUS` is used. Colored by level (warn at 100,000, error
  at 1,000,000) and plotted as a trend graph over up to 30 minutes of samples
  collected while the tab is refreshed. The value is never shown as `0` when it
  could not be read; it is labeled unavailable with the reason.
- **Active Transactions**: the number of open InnoDB transactions, how many are
  in LOCK WAIT, and the age and connection id of the oldest one (warn at 60
  seconds, error at 600 seconds). The full list is in the Transactions tab.
- **Latest Deadlock**: the detection timestamp, the number of transactions
  involved, which one was rolled back, and the cumulative deadlock count since
  startup when `innodb_metrics` reports it. InnoDB keeps only the most recent
  deadlock. `D` or `Enter` opens the full deadlock text with the statements
  syntax-highlighted. "No deadlock recorded" is the healthy default.

A colored banner summarizes the worst condition (history list length, a long
transaction, or transactions waiting on locks). A past deadlock does not change
the banner, because InnoDB cannot tell whether its cause is resolved.

The thresholds are fixed constants, not configurable.

## Refresh

Loads once when first opened and re-renders from cache when the tab is shown
again; `R` fetches fresh data. Like the other live tabs it offers opt-in live
updates: `L` starts and stops them, `I` cycles the shared refresh interval, and
only the visible tab queries the server.

The trend graph is drawn at full width at once, from the stored samples, and drawn
again when the pane is resized or shown again (it no longer starts small and grows
on the next load). The pane scrolls with the arrow, `Page Up`, `Page Down`, `Home`
and `End` keys.

## Privileges and availability

`SHOW ENGINE INNODB STATUS` and `information_schema.innodb_trx` need the
`PROCESS` privilege. Without it, the affected parts show "requires the PROCESS
privilege" and the banner says the view is limited; the history list length may
still be shown if `innodb_metrics` is readable. The tool never changes server
settings (it does not enable InnoDB metric counters or
`innodb_print_all_deadlocks`). The deadlock text is parsed loosely; if the layout
is not recognized, the raw section text is still shown. Very large status output
can be truncated by InnoDB, which can cut off the deadlock section.

First-class targets are MySQL 8.0, 8.4, 9.7 and later with Percona and Aurora
variants; MySQL 5.7 and MariaDB are best-effort (MDBA-0024).

## Keybindings

| Key | Action |
|-----|--------|
| R | Refresh now |
| L | Start / stop live updates |
| I | Cycle the refresh interval |
| D / Enter | Open the full latest-deadlock text |
| W | Send `SHOW ENGINE INNODB STATUS` to the SQL Workspace |

## SQL

All statements are tagged `/* mydba */` and written to the SQL log under
`administration.innodb_status`. The transaction summary lives in
`sql/admin/innodb_trx_summary.sql`.

---

# Filtering

Where applicable, lists should support dynamic filtering.

Filtering should be immediate and operate on the currently displayed data.

The user should not need to rerun queries simply to narrow the visible results.

---

# Refresh

Every Administration tab loads its data once when opened and does not poll the
server on its own. Refreshing is always available on demand with `R`.

The live-capable tabs (Process List, Connections, Transactions, InnoDB Locks,
Metadata Locks, InnoDB Status, and Replication) additionally offer opt-in **live updates**:

- `L` starts and stops live updates. Live updates are always off until turned
  on — nothing auto-starts.
- `I` cycles the refresh interval through a fixed set of choices — 5, 10, 30,
  and 60 seconds. The choice is shared by all live tabs and persisted to the
  `refresh_interval` setting.
- Only the visible tab queries the server; a background tab never refreshes.
  This also holds when you leave Administration (for example for the SQL
  Workspace): its live tabs stop querying until the screen is shown again.
- A statement running in the SQL Workspace does not affect the live tabs or
  `R`: the SQL Workspace has its own connection. Only in single-connection mode
  (the server refused extra connections) do the tabs skip a refresh and show
  "Connection busy" until the statement finishes.

Manual-only tabs (Users, Variables, Status) load once and refresh with `R`;
they have no live-update option. Status additionally reloads each time its tab
is shown, since counters change over time.

---

# Errors and Availability

Every tab shows failures the same way: the server's error and errno, unchanged,
with an optional short hint on the next line (see `docs/security.md`, Error
Reporting).

- **Unavailable or access denied** (missing sys schema, missing privilege such
  as `PROCESS`): the table shows one "unavailable" row with the reason. An
  empty table always means the query worked and found nothing.
- **Connection lost**: the last rows stay visible so they can still be read.
  The UI and Monitoring connections reconnect by themselves: the status bar
  shows "reconnecting (n/10)". While the Monitoring connection is down, loads
  use the UI connection, and the tab reloads when the connection is back. If it cannot be restored, the tool falls back to
  single-connection mode, or the message names the reconnect key (`X`).
- **Connection busy**: only in single-connection mode, while a statement runs
  in the SQL Workspace; refresh again when it finishes.
- `X` reconnects from any Administration tab (it is also available in the
  Object Browser and Monitoring; `F2`, `X` in the SQL Workspace).

---

# SQL Transparency

All SQL executed by the Administration module is recorded in the SQL log.

The application should never hide which statements are executed to retrieve administrative information.

---

# Design Principles

The Administration module follows these principles:

- Operational information before configuration.
- Fast access to commonly used administrative data.
- Dynamic filtering where appropriate.
- Concise presentation.
- SQL transparency.
- Familiar MySQL terminology.
- Consistent user interface.
```