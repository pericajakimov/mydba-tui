# Changelog

All notable changes to **mydba** are documented in this file.

The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and
the project uses [Semantic Versioning](https://semver.org/) (see
`docs/14-packaging.md`, Versioning).

This file records what has been built. Planned work lives in
[`ROADMAP.md`](ROADMAP.md) and the backlog in `docs/22-project-status.md`.

Until the first feature release is cut, `[Unreleased]` describes the current
behavior of the tool. It does not list intermediate changes to features that
were never released; that history is in git.

---

## [Unreleased]

Everything since the `0.1.0` skeleton: the first usable version of `mydba`.

### Added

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
- Lost connections are detected: the status bar shows "Connection lost", live
  updates stop, the last rows stay readable, and the message names the
  reconnect key.
- A view that cannot work on this server (missing sys schema,
  performance_schema, or privilege) says so with the reason instead of showing
  an empty result.
- The single shared connection is guarded so the UI and the SQL Workspace never
  use it at the same time; other screens show "Connection busy" while a
  statement runs. Reconnect and profile switching wait for it to finish.
- Application log (`~/.config/mydba/logs/app.log`): start, connect, disconnect,
  reconnect, connection lost, handled errors, and uncaught exceptions with
  tracebacks; passwords are masked.
- SQL log (`~/.config/mydba/logs/sql.log`): every statement the tool runs, one
  line each, with duration and source.
- Application SQL lives in `.sql` files inside the package and is tagged
  `/* mydba */`; connections report `program_name = mydba`. SQL typed by the
  user runs exactly as written.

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
- Spec-driven development with Kiro (`docs/21-spec-driven-development.md`) and a
  living project status (`docs/22-project-status.md`).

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

[Unreleased]: https://github.com/pericajakimov/mydba-tui/compare/v0.1.0...HEAD
[0.1.0]: https://github.com/pericajakimov/mydba-tui/releases/tag/v0.1.0
