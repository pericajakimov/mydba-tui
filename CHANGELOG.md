# Changelog

All notable changes to **mydba** are documented in this file.

The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and
the project uses [Semantic Versioning](https://semver.org/) (see
`docs/packaging.md`, Versioning).

This file records what has been built. Planned work lives in
[`ROADMAP.md`](ROADMAP.md).

`[Unreleased]` collects changes made since the last release. `[0.8.0]` is the
first feature release: it describes the tool by module and does not list the
intermediate changes made on the way; that history is in git.

---

## [Unreleased]

### Added

#### Schema page (`schema-details`, MDBA-0036)

- Selecting a schema in the Object Browser shows a page with: character set and collation
  (and default encryption and the read-only flag on MySQL 8.0); size (data, index, total,
  free space, fragmentation, free of file, rows, share of the server); object counts;
  storage engines; the 10 largest tables; **facts to look at**; and grants.
- The facts name what they are about: tables **without a primary key** (checked in
  `table_constraints`, so a table with only a unique `NOT NULL` key is listed too), tables
  with another collation than the schema (both collations shown), fragmented tables
  (size, free space, free share of the file), and auto increment columns at 80% or more of
  their range (warning from 80%, critical from 95%). Lists are cut at 20 tables with a
  "more not listed" line; the counts are complete.
- Grants: the global and schema level rows that apply (pattern grants such as `app\_%`
  included), then the grants on single tables, views, columns, procedures and functions.
  An account with every privilege shows as `ALL PRIVILEGES [WITH GRANT OPTION]`; long lists
  wrap under the Privileges column; every comma is followed by a space.
- The details of all schemas are read once, in the background, right after the connection
  is up (5 aggregate statements, about 30 to 270 ms locally), kept in memory and read again
  with `R`. Selecting a schema sends no statement. The page header shows when it was read.
- `G` copies the page as plain text (sizes also as exact byte counts) and `F` saves it.
- Look: every block has a coloured title and a thin rule above it; the findings title is
  orange with findings and green without; grant levels (`GLOBAL`, `SCHEMA`, `TABLE`,
  `COLUMN`, `PROCEDURE`, `FUNCTION`) have one colour each; accounts are drawn as
  **user**`@`host with a host that has `%` in red. Colours are theme variables and follow the
  light and the dark theme.
- The Object Browser tree and the schema page have a visible frame that is bright when they
  have focus (`F4` switches), as the SQL Workspace results panel has.
- Help topic `browser/schema` (72 topics now).

#### Replication (`replication-channels`, MDBA-0037)

- Replication has one place: Administration, Replication. The tab has sub-tabs: **General**
  and one per channel (`channel: <name>`, `channel: default`), the label in the colour of the
  channel. Tabs are added and removed as channels appear and go; the active tab and the scroll
  position are kept. The banner (verdict over all channels) and the live status line stay
  above the sub-tabs.
- **General:** a lag graph with one line per channel and a legend; **Facts to look at**
  (findings that name the channel, worker or `user@host`); a channel summary table; Replication
  Clients; Binary Logs; the server GTID `Executed` and `Purged` sets; Galera/PXC.
- **Channel tab:** its own graph, Source, Position, Applier with a workers table (at most 8
  per channel, errors and busy first), Delay, Last transaction (last applied, applied after
  commit, last queued only when different), Errors, Filters and GTID retrieved.
- **Replication Clients:** every thread that reads the binary log (`Binlog Dump` and
  `Binlog Dump GTID`, from `performance_schema.threads`): host, user, GTID or position
  streaming, open time, encrypted (TLS version and cipher), compressed (algorithm), bytes sent
  and rate, state, and a MySQL replica mark (server id and UUID) when the client can be
  matched with `SHOW REPLICAS`, otherwise a dim dash.
- **Findings:** stopped threads, errors, lagging channels (30 s plus the channel's `SQL_Delay`),
  lag not known, backlog not applied (512 MB), relay log size (4 GB), delayed channels
  (information) and clients without encryption or compression; 20 lines per kind.
- **Graph:** braille, 10 rows; a fixed time window (dot columns times the refresh interval,
  `-8m 20s` ... `now`) that changes only on a resize or an interval change; samples placed by
  time and joined up to 1.5 intervals, longer pauses and `NULL` are gaps; of equal lines only
  the first in legend order is visible; the y axis ends at 40 s and grows in steps of 40 s. The
  graph fills only while live updates are on (`L`) or on `R`.
- GTID sets are readable: one UUID entry per line, aligned.
- Statements: 7 per load for a replica with channels and no client, 7 for a source with clients,
  5 for a standalone server (all `SHOW` and `SELECT`). Old column names of `SHOW SLAVE STATUS`
  are mapped; MySQL 5.7 and MariaDB are best effort.
- Help topic `administration/replication-channel`; `administration/replication` rewritten.

#### Highlighted queries (`performance-query-highlight`)

- Administration, Performance, **Top Queries** and **Full Scans**: the `query` column is
  highlighted like SQL elsewhere in the app (same highlighter, same colours). The statement is
  shown on one line (whitespace and line breaks collapsed) and cut to 60 characters plus `…`,
  as before. `Enter`, `G`, the filter and the row key use the full text and are unchanged.
  Light themes are not covered (see `sql-highlight-themes` in the roadmap).

### Changed

- The table **Grants** tab uses the same account colours, level colours and privilege
  wrapping as the schema page.
- `make test` runs the tests in parallel (`pytest-xdist`, `JOBS=6`): about 1 minute instead
  of 6. `make test-serial` is the old run; `make test-spec FILES="..."` runs chosen files.
- Documents in `docs/` lost their number prefix (`docs/23-key-reference.md` is now
  `docs/key-reference.md`, and so on for all 25 files) because a number is a position
  and positions change; every link in the repository was updated. New `docs/README.md`
  is the documentation index, grouped by purpose. Decisions keep their ids (`MDBA-NNNN`,
  `ADR-NNNN`).
- Project tracking: `ROADMAP.md` is the only plan and status document, with a status
  column per spec; `docs/21-project-status.md` is removed. Specs of released versions
  move to `.kiro/specs/_archive/<version>/`; the roadmap keeps only the last released
  version, the one in progress and the future.

### Removed

- The **Replication** sub-tab of Monitoring, its sampler read and its help topic
  `monitoring/replication`. A Monitoring tick sends no replication statement.

### Fixed

- Selecting a schema while a table is still loading no longer lets the late table result
  replace the schema page.
- The InnoDB Status trend graph is drawn at full size at once and the pane scrolls with the
  arrow, `Page Up`, `Page Down`, `Home` and `End` keys.
- The reader of `SHOW SLAVE STATUS` now maps the old column names (`Slave_IO_Running`,
  `Master_Host`, ...), so a server that uses them shows its channels.

---

## [0.9.0] - 2026-12-14

Daily Use. This release removes the daily friction: one keymap for the whole app, copy
and save of everything you see (also from a server to your own clipboard), user-defined
profile groups, right-aligned numbers, SQL comments and hints shown as code, a faster and
UI-thread-free app on slow links, a detailed application log, and the `F1` help browser
with 71 topics.

### Added

- A new setup (no `profiles.yaml`) now gets one starter profile: `Local`, group
  `DEV`, host `127.0.0.1`, port `3306`, no username or password. The user can
  edit or rename it, or use it as an example for new profiles.

#### Help (`contextual-help`, MDBA-0035)
- `F1` opens a help browser in a big modal, at the topic for the part of the screen that
  has focus: the panel when no sub tab has focus, the sub tab when it has focus, a detail
  window when one is open. A home page lists all topics by area; `N` and `P` walk the
  reading order, `[` and `]` go back and forward, `Ctrl+F` or `/` searches all topics
  (title, keywords, headings and text; results are ranked and the words are highlighted),
  `G` copies and `F` saves the open page.
- 71 topics in `src/mydba_tui/help/`, one Markdown file each, in three parts: **What it is**,
  **Using this view**, **DBA notes**. They cover every Object Browser tab, every
  Administration tab, detail window and Performance sub tab, Monitoring, the SQL Workspace
  and its menus, Connections, seven general topics, and four DBA guides (find a blocking
  transaction, read replication lag, find the slowest queries, read an InnoDB deadlock).
  Pages use colour, tables and fixed callouts (**Tip**, **Watch for**, **Why it matters**,
  **Do**, **Note**). Keys in a page come from the key map (`{keys}`), so they cannot go
  stale.
- A screen declares its topic with `@help_topic`; tests fail when a declared topic has no
  file, when a file is invalid or unused, when a tab has no topic, or when a key named in
  a page is not in the key map. New `docs/help-content-guide.md` and
  `.kiro/steering/help-content.md` describe how to write and keep the help.
- Help files are package data (`pyproject.toml`).

#### Keymap (`keymap-review`, MDBA-0033)
- One key table (`ui/keymap.py`) builds every screen's bindings; new
  `docs/key-reference.md` lists every key, ours and Textual's, and a test keeps
  it in line.
- Module keys: `B` Object Browser, `A` Administration, `M` Monitoring, `W` SQL
  Workspace, `C` Connections work from every module (`S` is kept for Settings).
- `F1` opens a help modal on every screen (empty for now; the content comes with
  `contextual-help`).
- SQL Workspace: `F2` more-actions menu, `F6` explain menu, `F7` editor full
  screen, `F8` results full screen, `Ctrl+A` selects all.
- A footer of up to two lines that shows every key of the screen (the Workspace
  needs 14), with `Ctrl+P` (command palette) shown.
- A message when a statement finishes while the results are hidden.

#### Copy text (`copy-text`, MDBA-0034)
- **`G` copies what you see**, with no mouse, on the Object Browser tabs, every
  Administration tab and detail view, and the SQL Workspace results; **`F` saves the
  same text to a file** (a file dialog with a proposed name; it asks before
  overwriting). In the SQL editor, where letters type, `Ctrl+G` copies the SQL (the
  selection, or all of it) and `Ctrl+S` saves it.
- Views about SQL (Process List, Transactions, InnoDB Locks, Metadata Locks, the
  deadlock, grants, Top Queries and Full Scans, DDL and definitions) copy the
  statements, closed with `;`, with the details as `-- ` comments above them, so the
  text can be pasted into the Workspace and run. Views that only inform
  (Replication, InnoDB Status, Variables, Status, info tabs) copy plain text; a
  variable is `name = value`. A grid row copies the full statement, not the cut cell.
  Data that is still loading (a statement history, grants, a digest sample) is waited
  for.
- The copy reaches the clipboard of your own machine, also from a server over ssh or
  AWS SSM (OSC 52), with a local tool where one works. A new `clipboard` setting
  (`auto`, `osc52`, `local`, `off`, each explained in `settings.yaml`) tunes it. The
  message says what happened: green, "sent to the terminal" with the `F` way out, or a
  warning when the text is only in the app's clipboard (a terminal that is known not to
  take it, `tmux` that cannot pass it on, a text over 74,000 bytes).
- `docs/terminal-test-plan.md`: the terminals and set-ups to try before 1.0.
- Spec `copy-text` (`.kiro/specs/_archive/0.9.0/copy-text/`); whole-grid export is the later item
  `grid-export`.
#### SQL comments and hints (`sql-comments-and-hints`)
- Version comments (`/*!80000 ... */`, MariaDB `/*M!100100 ... */`) and optimizer
  hints (`/*+ ... */`) are shown as code, not as notes: own marker styles, the
  content of a version comment highlighted as SQL, hint names in bold. Plain
  comments keep their style; `--` is a comment only when whitespace follows it.
- The SQL Workspace editor and the read-only SQL area use the same highlighter
  as the DDL views and other SQL views (one tokenizer and style table in
  `utils/sql_tokens.py`), so SQL looks the same everywhere.
- `Ctrl+Shift+F` keeps and formats version comments and hints. Partition
  clauses (`PARTITION BY ...`) get their own layout, one partition per line.
  sqlglot used to drop such blocks or turn them into plain comments.
- A statement the formatter cannot read is left as written and counted in the
  notification; the other statements are still formatted (before, one such
  statement stopped the whole format).
- The SQL log keeps comments, version comments and hints as sent (it used to
  strip them). `///` is written where a `--` or `#` comment ends, for example
  `-- comment /// SELECT 1`.
#### Grid alignment (`grid-alignment`)

- Numeric columns are right-aligned, header included, in all Administration
  grids (including Performance and its drill-downs), Variables and Status, and
  the SQL Workspace result table (both result formats). One shared rule in
  `renderers/table.py`: all values are numbers or blank; formatted values such
  as `1,234`, `12.5 ms`, `42%`, `0 ps` and `0 bytes` count as numbers.
- Performance grids colour number-shaped values with the number colours.
- Exports, the log file copy of results and `\G` output are unchanged.

#### Profile groups

- User-defined profile groups (name, colour, order) replace the fixed
  environments PROD, STAGE, QA, DEV. They are stored in `profiles.yaml` under
  `profile_groups`; the default list is DEV, QA, STAGE, PROD. A profile's
  `environment` field is now `group` (the old key is not read).
- **G** in the Connection Profiles screen opens a Groups screen: add, edit
  (name, colour, live preview), delete (with the number of profiles affected),
  and move groups (`U` / `N`). Renaming a group renames its profiles.
- Profiles with an empty or undefined group are listed under **Ungrouped**,
  last, in white. The status bar shows the group name in the group's colour.

#### Credits and libraries

- `docs/credits-and-libraries.md`: credits Dolphie and Harlequin as visual
  inspiration (no code used), and lists every runtime and development library
  with its purpose, version, licence, and link, plus licence notes for the 1.0
  executables. The README has a Credits section.

#### Round trips

- Load lines in `app.log` end with `statements=N`, the number of statements the
  load sent (counted in the SQL log layer; never SQL text).
- `scripts/probe_round_trips.py`: a read-only probe that times the combined reads
  and the replication statements on a server through a stored profile.
- Rule in `docs/coding-standards.md` (SQL Round Trips) and MDBA-0030: get the
  data a screen needs in as few round trips as possible, preferably one.

#### Application log (`app-logging`, MDBA-0028)

- Every `app.log` line carries a run id and the thread name; a start block
  records version, Python, Textual, mysql-connector, operating system, terminal
  size, and the settings in effect, and a stop line records the run duration.
- `mydba --log-level LEVEL` sets the log level for one run (not saved).
- Screen changes are logged with the time until the screen is shown; loads in
  Administration, the Object Browser, and Monitoring are logged with source,
  role, row count, and duration (`DEBUG`, or `INFO` when slow or failed); kill,
  export, live updates, interval, theme, and settings saves are logged.
- A UI-thread stall detector logs a `WARNING` when the interface does not
  respond for more than 250 ms, and the UI thread's stack at `DEBUG`.
- A redacting formatter masks password-like text in every line and traceback; a
  log file that cannot be written no longer stops the application.

### Changed
- SQL Workspace: the statement in each result block is highlighted like the editor
  (it was grey). The editor has focus every time the Workspace is shown, `F4` works
  from the real focus (the first press used to do nothing after a return), the results
  panel has the same focus frame as the editor, and both parts have a title. One focus
  frame everywhere: the filter boxes and the Replication and InnoDB panes use the theme's
  border colour like the editor, not the accent colour.
- The tables in the Performance detail views (breakdowns) are the same `DataTable` as
  the main grids: numbers right-aligned, `ms` / `ps` values coloured, a cursor, and
  scrolling with the keyboard (`Tab` moves into the table).
- `Ctrl+S` in the SQL Workspace names what it saved ("Saved the SQL to ..."); the footer
  drops `^O Open` first on a narrow terminal.

- **Keys moved (SQL Workspace):** format `Ctrl+Shift+F` is now `F3`; switch focus
  `F6` is `F4`; EXPLAIN `F7`, `Shift+F7`, `F8` are now one menu on `F6` (`T`, `J`,
  `A`); export `Ctrl+E`, direct export `Ctrl+Shift+E`, clear `Ctrl+L`, row limit
  `Ctrl+R`, session log `Ctrl+Shift+S` and reconnect `Ctrl+Shift+X` are now in the
  `F2` menu (`E`, `D`, `L`, `R`, `G`, `X`). `F5`, `F9`, `F10`, `Ctrl+S`,
  `Ctrl+O` and `Esc` are unchanged. No old key keeps working.
- **Keys moved (other screens):** the Object Browser's switch panel `F6` is now
  `F4`; in the Process List kill connection is `K` (case no longer matters), kill
  query is `Q` (was `k`), hide sleeping is `H` (was `S`); "To Workspace" is `T`
  (was `W`) on Process List, Transactions, InnoDB Status and Top Queries;
  Transactions and the lock tabs kill with `K`; Groups move with `Shift+Up` /
  `Shift+Down` (were `U` / `N`).
- All letter keys work in both cases.
- Format, loading a file and sending a query from Administration are one undo
  step each, and the last one no longer erases the undo history.
- The Replication and InnoDB Status pane titles no longer list keys.

- Fewer round trips on slow links (`remote-connection-speed`, MDBA-0030). Measured
  on Aurora over an SSH tunnel (about 330 ms per statement):
  - A Monitoring tick is 2 statements (was 10): `SHOW GLOBAL STATUS` and one
    combined select; about 0.67 s instead of 3.3 s. Replication is read in the tick
    only on a server with replica channels.
  - Server detection at connect is one statement (was 7); the role comes from the
    configured replica channels and the attached replicas.
  - The UI and Monitoring session limits are one `SET SESSION` per connection (was 3).
  - The InnoDB Status tab sends 2 statements (was 4).
  - The SQL Workspace no longer sends `SELECT DATABASE()` after every run.
  - Replication statements are chosen by server version: the failing
    `SHOW BINARY LOG STATUS` before `SHOW MASTER STATUS` on 8.0 is gone.
  - Every combined read falls back to the separate statements when the server or
    account cannot run it, and remembers that for the connection.
- The UI thread no longer sends any statement: expanding tree nodes, opening an object
  (tabs, DDL), sample data, Administration detail dialogs, kills, SQL Workspace
  autocomplete, and the Monitoring sample without a Monitoring connection all read on
  worker threads and show "Loading…" until the data arrives. A `WARNING` in `app.log`
  (`Query on UI thread`) reports any statement that still runs there.
- Disconnecting and reconnecting no longer freeze the interface while a Monitoring tick
  finishes: the old sampler and connections are stopped and closed on a separate thread.
- Administration loads without a Monitoring connection now run on a worker over the UI
  connection (before, on the UI thread).
- Returning to the Object Browser from another screen is instant: it no longer
  clears the tree and content or queries on the UI thread. The schema list is
  merged in the background, and the dependency graph is built once per
  connection on a worker thread (not on every return). `R` reloads the tree and
  rebuilds the graph.
- Server detection at connect runs on the connect worker, so the interface does
  not freeze after connecting.
- Administration loads only the tab that is shown; before, opening it started
  loads for every tab at once.
- The `app.log` line format now includes the run id and thread name.

### Fixed

- Monitoring graphs appeared small in the top left corner for a few seconds after a
  sub tab was selected. A graph now draws only when its box has a size and draws
  again when the box is resized or its tab is shown, from the history already in
  memory (no statement, no sampler change). `Graph draw` and `Graph skipped`
  DEBUG lines in `app.log` (`monitoring-graph-render`).
- Profiles with an `environment` value other than the four fixed ones were not
  shown and could not be edited; they now appear under Ungrouped and open in
  the form.
- The Connection Profiles cursor skips group headers, so only profiles can be
  selected.

- The stall watchdog reported the application shutdown as a UI stall (Textual stops its
  timers before `on_unmount`); it is stopped first now.
- An SSH tunnel forwarder thread ended with an uncaught `EOFError` in `app.log` when a
  reconnect closed the old tunnel; it now ends quietly.
- The `log_level` comment in `settings.yaml` describes what each level records.

---

## [0.8.0] - 2026-12-06

Everything since the `0.1.0` skeleton: the first usable version of `mydba`.
Milestones 1 to 7 are complete; Milestone 8 (Polish) is partly done (error
handling and the connection model).

### Added

#### Connection model (ADR-0008, MDBA-0027)
- One server per process, three connections to it, each with its own job and its
  own `program_name` in the process list: `mydba [sql workspace]` (your session),
  `mydba [tui]` (Object Browser, details, kills, autocomplete), and
  `mydba [monitoring]` (background sampling and Administration data loading).
- A long statement in the SQL Workspace no longer blocks anything: browse,
  Administration, and Monitoring keep working. You can leave the Workspace while it
  runs; a message tells you it keeps running, and a message that stays until
  dismissed (`Ctrl+N`, any screen) tells you when it is done.
- `F9` cancels the running statement (`KILL QUERY` from the UI connection; a
  short-lived connection in single-connection mode). `Ctrl+C` still copies.
- The tool never runs inside your transaction or session settings. The UI and
  Monitoring connections carry fixed limits (lock waits 5 s, `SELECT` 10 s).
- Monitoring samples in the background after the first time you open it, so the
  graphs are full when you come back. One status snapshot per tick feeds every
  sub-tab.
- Every Administration data load (first load, `R`, live refresh) runs on a worker
  thread over the Monitoring connection; the interface never waits for it.
- The UI and Monitoring connections reconnect by themselves (10 attempts over about
  two minutes; stops at once on access errors). If the UI connection cannot be
  kept, the tool runs in single-connection mode. Manual reconnect (`X`,
  `Ctrl+Shift+X`) drops all three connections and opens three new ones, giving you
  a fresh session (`X` outside the SQL Workspace asks first). Prompted passwords
  are kept in memory in obfuscated form for reconnects, never on disk.
- Your SQL session ID is in the status bar. The Process List, Transactions, InnoDB
  Locks, and Metadata Locks show an icon column: orange `▶` your SQL Workspace
  session, orange `◆` the tool's UI and Monitoring sessions, gray `●` all others.
  The UI and Monitoring sessions cannot be killed; killing your own Workspace
  session needs a strong confirmation.
- `Ctrl+N` dismisses messages on any screen.

#### Connection Manager

- Connection profiles with environment grouping and colored environment labels.
- Credentials from profile fields, `.mylogin.cnf` login paths, and `.my.cnf`
  option files; password prompt when needed.
- SSL modes and SSH tunnels.
- `mysql`-style command line options (`-h`, `-P`, `-u`, `-p`, `-D`, `-C`, and
  more) to connect directly.
- Server detection after connecting: vendor (Oracle MySQL, Percona, PXC,
  Aurora, MariaDB), version, role, and capabilities.
- Reconnect to the same profile (`X` in the Object Browser, Administration, and
  Monitoring; `Ctrl+Shift+X` in the SQL Workspace). A same-endpoint reconnect
  keeps the SQL Workspace editor and session log; switching to a different
  endpoint starts a clean workspace.

#### Object Browser

- Browse schemas, tables, views, procedures, functions, events, and triggers.
- Per-object tabs: General, Columns, Indexes (with sizes), Partitions, Foreign
  Keys, Triggers, Grants, Dependencies, DDL, and Sample Data (first or last
  rows on demand; no table data is loaded automatically).
- Dependency analysis built with sqlglot: parses procedural SQL into a
  bidirectional dependency graph, including foreign keys.

#### SQL Workspace

- SQL editor with a MySQL syntax highlighter that covers procedural SQL.
- Run the selection or the whole script (`F5`); statements run on a worker
  thread so the interface stays responsive.
- Typed, colored result output, JSON highlighting, vertical (`\G`) output,
  horizontal scrolling, and a configurable row display limit.
- `EXPLAIN`, `EXPLAIN FORMAT=JSON`, and `EXPLAIN ANALYZE`.
- Context-aware autocomplete (statement starters, schema objects, columns after
  a dot).
- SQL formatter (`Ctrl+Shift+F`) built on sqlglot.
- Session log with owner-only file permissions and save-to-file.

#### Administration

A tabbed screen (`A` from the Object Browser). Every tab loads once and
refreshes with `R`; the live-capable tabs offer opt-in live updates (`L`) on a
shared refresh interval (`I`: 5, 10, 30, 60 s). Only the visible tab on the
visible screen queries the server. All tabs are filterable (`/`).

- **Process List:** live sessions from `performance_schema.processlist` (MySQL
  8.0+), with the client program name, hide-sleeping toggle, session detail,
  `KILL QUERY` and `KILL` with confirmation (never the tool's own session), and
  open the query in the SQL Workspace (`W`).
- **Connections:** connection counts grouped by user and client host.
- **Transactions:** active InnoDB transactions, longest first, with the
  connection's recent statement history from performance_schema, kill, and
  open in the SQL Workspace.
- **InnoDB Locks:** row-lock waits from the sys schema (blocked and blocking
  sessions, lock modes explained, blocker's statement history), kill the
  blocker.
- **Metadata Locks:** table metadata-lock waits ("Waiting for table metadata
  lock") from the sys schema, with the blocker's statement history and kill.
- **InnoDB Status:** a concise summary instead of the full
  `SHOW ENGINE INNODB STATUS` output: history list length with levels and a
  30-minute trend graph, an active-transaction summary, and the latest detected
  deadlock with its full text (`D` or `Enter`).
- **Users:** accounts grouped by role (derived in SQL), with grants on demand.
- **Variables** and **Status:** global variables and status counters with
  filtering and a full-value view.
- **Replication:** a role- and vendor-aware cockpit with a health verdict, live
  replica-lag graph, per-channel status, binary logs, connected replicas, GTID
  state, and Galera/PXC cluster state.
- **Performance:** sys schema diagnostics in nine sub-tabs (Top Queries, Users,
  Hosts, Waits, I/O, Tables, Indexes, Full Scans, Memory) with drill-down into
  the related breakdown views; statements can be sent to the SQL Workspace and
  redundant indexes come with ready-to-run `DROP` statements.

#### Monitoring

- A lightweight live dashboard (`M` from the Object Browser) with five sub-tabs:
  Overview, InnoDB, Throughput, Locks, and Replication. Each is a 2×2 grid of
  braille graphs plus an instant-metrics strip.
- Metrics come from one cheap `SHOW GLOBAL STATUS` snapshot per tick, with
  per-second rates from counter deltas (safe across server restarts).
- Live by default: `L` pauses, `R` samples now, `I` cycles the shared interval.
  All sub-tabs sample while the screen is shown, so switching sub-tabs leaves no
  gap; sampling stops when you leave the screen.
- Graphs use a fixed 30-minute window that fills from the right, with value
  and time axes (shared with the Replication lag graph).

#### Export

- Ten built-in formats: CSV, CSV (semicolon), TSV, SQL INSERT, SQL INSERT
  (batch), JSONL, JSON, XML, HTML, and Markdown, discovered as plugins.
- Export the last result set (`Ctrl+E`), or stream a query straight to a file
  (`Ctrl+Shift+E`).

#### Errors, logging, and transparency

- One error format everywhere: category, errno, the server's message unchanged,
  and an optional hint line (MDBA-0026).
- Lost connections are detected and named in the status bar ("UI connection lost,
  reconnecting (3/10)"); the last rows stay readable.
- A view that cannot work on this server (missing sys schema,
  performance_schema, or privilege) says so with the reason instead of showing
  an empty result.
- Every connection is guarded so two threads never use one at the same time
  (the MySQL C driver crashes otherwise). Only in single-connection mode do other
  screens show "Connection busy" while a statement runs. Reconnect and profile
  switching wait for a running statement to finish.
- Application log (`~/.config/mydba/logs/app.log`): start, connect, disconnect,
  reconnect, connection lost, handled errors, and uncaught exceptions with
  tracebacks; passwords are masked.
- SQL log (`~/.config/mydba/logs/sql.log`): every statement the tool runs, one
  line each, with duration and source.
- Application SQL lives in `.sql` files inside the package and is tagged
  `/* mydba */`. SQL typed by the user runs exactly as written. Each SQL log line
  names the connection that ran it (for example `administration.processlist@monitoring`).


#### Configuration

- Documented `settings.yaml`: theme, log level (default `INFO`), SQL log on or
  off, refresh interval (default 5 s), export format, result format, and SQL
  formatter rules.
- Textual themes, selectable in-app.

#### Project

- Supported servers (MDBA-0024): MySQL 8.0, 8.4, 9.7 and later (including the
  future 26.x series) with Percona and Aurora variants are first-class; MySQL
  5.7 and MariaDB are best-effort.
- MIT license (MDBA-0025).
- `make all` runs format, lint, type check, and tests, then starts the app.
- Spec-driven development with Kiro (`docs/spec-driven-development.md`) and a
  living project status (since 0.10.0 part of `ROADMAP.md`).

---

## [0.1.0] - 2026-07-17

### Added

- Repository structure and Python package layout (`src/mydba_tui/`).
- Minimal Textual application shell and placeholder screens.
- Project documentation set (`docs/`): vision, philosophy, architecture, UI and
  navigation principles, module designs, coding standards, roadmap.
- Initial architecture decision records (ADR-0001 to ADR-0007) and the decision
  log.
- Contribution guidelines.

[Unreleased]: https://github.com/pericajakimov/mydba-tui/compare/v0.9.0...HEAD
[0.9.0]: https://github.com/pericajakimov/mydba-tui/compare/v0.8.0...v0.9.0
[0.8.0]: https://github.com/pericajakimov/mydba-tui/compare/v0.1.0...v0.8.0
[0.1.0]: https://github.com/pericajakimov/mydba-tui/releases/tag/v0.1.0
