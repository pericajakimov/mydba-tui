# Decision Log

## Purpose

This document records architectural and design decisions made throughout the development of `mydba`.

The purpose is to preserve the reasoning behind important decisions so they are not revisited unnecessarily and future contributors understand why specific approaches were chosen.

This document is append-only. Decisions should never be modified after implementation. If a decision changes, a new entry should be added explaining the new direction.

---

# Decision Format

Each decision follows the same structure:

- ID
- Date
- Status
- Decision
- Rationale

Status values:

- Accepted
- Superseded
- Deprecated

---

# MDBA-0001

**Status:** Accepted

## Decision

The project is a terminal user interface (TUI) application built using the Textual framework.

## Rationale

The target users work primarily over SSH on Linux tooling servers. A TUI provides a significantly better user experience than the traditional MySQL client while remaining lightweight and terminal-native.

---

# MDBA-0002

**Status:** Accepted

## Decision

The application uses the standard Python MySQL driver instead of MySQL Shell.

## Rationale

The Python driver provides everything required for the initial implementation while reducing complexity and external dependencies.

Future MySQL Shell integration, such as dump utilities, may be implemented as an optional plugin or module.

---

# MDBA-0003

**Status:** Accepted

## Decision

Official Linux releases are built on Ubuntu.

## Rationale

Development takes place primarily on macOS, but release artifacts should be built on the target operating system to maximize compatibility with production tooling servers.

---

# MDBA-0004

**Status:** Accepted

## Decision

The project naming is:

- Repository: `mydba-tui`
- Python package: `mydba_tui`
- Executable: `mydba`

## Rationale

This naming clearly separates the repository, Python package, and installed executable while keeping the command users type short and memorable.

---

# MDBA-0005

**Status:** Accepted

## Decision

`mydba` is a MySQL administration tool, not an Aurora administration tool.

## Rationale

The application should support Oracle MySQL, AWS Aurora, Percona Server, and Percona XtraDB Cluster.

Server-specific functionality is enabled automatically only when supported by the connected server.

---

# MDBA-0006

**Status:** Accepted

## Decision

Metadata-first navigation is preferred over data-first navigation.

## Rationale

DBAs spend far more time inspecting metadata than browsing table contents.

The Object Browser should therefore present metadata immediately, while actions such as viewing sample data remain explicit user actions.

---

# MDBA-0007

**Status:** Accepted

## Decision

The primary navigation model is keyboard-driven using function keys.

## Rationale

Professional DBAs spend long periods in terminal sessions.

Function keys are easy to discover, easy to document in the UI, and avoid complex keyboard shortcuts that are difficult to remember.

---

# MDBA-0008

**Status:** Accepted

## Decision

The application should always display a visible navigation guide.

## Rationale

Users should never need to memorize keyboard shortcuts.

Available actions should always be visible on screen.

---

# MDBA-0009

**Status:** Accepted

## Decision

The SQL Workspace follows the execution model of SQL Server Management Studio.

## Rationale

- F5 executes SQL.
- If text is selected, execute only the selection.
- Otherwise execute the entire editor contents.

This behavior is familiar, predictable, and efficient.

---

# MDBA-0010

**Status:** Accepted

## Decision

Vertical query output should follow the style of the MySQL client (`\G`).

## Rationale

Professional MySQL DBAs are already familiar with this format.

Field names remain right-aligned before the separator, while JSON values receive enhanced formatting and syntax highlighting.

---

# MDBA-0011

**Status:** Accepted

## Decision

JSON values are automatically formatted when displayed.

## Rationale

Indented, syntax-highlighted JSON is significantly easier to inspect than compact one-line JSON documents.

---

# MDBA-0012

**Status:** Accepted

## Decision

Connection profiles represent endpoints rather than users.

## Rationale

A profile primarily identifies a database endpoint.

Usernames may optionally be stored with the profile, but passwords should normally be entered at connection time.

---

# MDBA-0013

**Status:** Accepted

## Decision

Passwords are not stored by default.

## Rationale

Most production deployments use shared tooling servers.

Avoiding stored passwords minimizes credential exposure while remaining compatible with existing MySQL credential mechanisms.

---

# MDBA-0014

**Status:** Accepted

## Decision

The application integrates with existing MySQL credential files.

## Rationale

When available, `.my.cnf` and `.mylogin.cnf` should be reusable to preserve compatibility with the existing MySQL ecosystem.

---

# MDBA-0015

**Status:** Accepted

## Decision

The active environment is always visible in the application header.

## Rationale

Production mistakes are often caused by losing awareness of the connected environment.

Persistent environment indicators reduce this risk.

---

# MDBA-0016

**Status:** Accepted

## Decision

Environment colors are defined by connection profiles.

## Rationale

Recommended mapping:

- Production → Red
- Stage → Orange
- QA → Blue
- Development → Green

This provides immediate visual context.

---

# MDBA-0017

**Status:** Accepted

## Decision

Monitoring is intentionally lightweight.

## Rationale

Detailed performance analysis belongs in dedicated monitoring platforms such as PMM.

`mydba` focuses on providing a quick operational overview.

---

# MDBA-0018

**Status:** Accepted

## Decision

Every SQL statement generated by the application is logged.

## Rationale

The SQL log allows DBAs to understand exactly how the application retrieves metadata and operational information, making behavior transparent and simplifying optimization.

The SQL log contains only SQL statements.

---

# MDBA-0019

**Status:** Accepted

## Decision

Application logs and SQL logs are stored separately.

## Rationale

Operational debugging and SQL transparency serve different purposes and should not be mixed.

---

# MDBA-0020

**Status:** Accepted

## Decision

Each `mydba` instance owns exactly one database connection.

*Superseded in part by MDBA-0027: one server per process still holds, but it is now three connections to that server.*

## Rationale

Working with multiple servers is achieved by running multiple application instances.

This mirrors the workflow of the standard MySQL client and avoids confusion between active sessions.

---

# MDBA-0021

**Status:** Accepted

## Decision

The Export Framework is plugin-based.

## Rationale

The initial release supports CSV, TSV, SQL INSERT, and JSONL while allowing additional export formats to be added without modifying the core application.

---

# MDBA-0022

**Status:** Accepted

## Decision

Long-running exports stream rows directly to the destination file.

## Rationale

Streaming minimizes memory usage and enables exporting very large result sets.

---

# MDBA-0023

**Status:** Accepted

## Decision

The project prioritizes familiarity over novelty.

## Rationale

Professional MySQL DBAs should feel immediately comfortable using `mydba`.

The application should behave like a natural extension of the existing MySQL command-line ecosystem rather than introducing entirely new interaction models.

---

---

# MDBA-0024

**Status:** Accepted (2026-11-29)

## Decision

Supported server targets:

- **First-class:** Oracle MySQL 8.0, 8.4 (LTS), 9.7, and later releases including the future 26.x series; Percona Server and Percona XtraDB Cluster (all variants) on those versions; AWS Aurora MySQL (all variants, v3 and later).
- **Best-effort:** MySQL 5.7 and earlier, and MariaDB.

First-class means features are designed against these servers, tested against them, and bugs are fixed first. Best-effort means the tool must connect and degrade gracefully (no tracebacks, unavailable data labeled), but nothing is designed or tested for those servers and issues seen only there are fixed when cheap. No code is added solely to support them.

Version checks must compare (major, minor) tuples and must not assume a maximum major version, so releases such as 9.x and 26.x are not treated as unknown.

## Rationale

The user base runs current MySQL, Percona, and Aurora fleets. Designing for MariaDB and 5.7 differences (no `sys` schema, different `information_schema` tables, different status text) adds cost and risk without serving that audience. It refines MDBA-0005, which stands.

---

# MDBA-0025

**Status:** Accepted (2026-11-29)

## Decision

The project is licensed under the MIT License (`LICENSE.md`).

## Rationale

MIT is permissive and simple, which fits a tool DBAs install on their own and on secured systems. Contributions are accepted under the same license.

---

# MDBA-0026

**Status:** Accepted (2026-11-29)

## Decision

Errors are shown with the server's message and errno unchanged. The application may add a short hint on a separate line, but never replaces or edits the original text. All failures go through one classifier (`services/errors.py`) and one presentation path (`ui/errors.py`), so every screen shows them the same way, and every handled error is written to the application log.

Services raise failures instead of returning empty results, so a view can always tell "nothing to show" from "could not look".

The single shared connection is guarded: worker threads wait for it, and the UI thread never waits and reports "Connection busy" instead. Live timers query only while their screen is shown.

## Rationale

DBAs need the real MySQL error to act on it and to search for it. A hint saves time, but a rewritten message hides information. The guard was added after a segmentation fault in the MySQL C driver when two threads used the connection at once. The split into separate connections is MDBA-0027 (`connection-model`).

---
# MDBA-0027

**Status:** Accepted (2026-12-06)

## Decision

A `mydba` process connects to exactly one server, using three connections: `mydba [sql workspace]` (the user's session), `mydba [tui]` (browser, Administration detail views and kills, autocomplete, cancel), and `mydba [monitoring]` (background sampling and all Administration data loading). The UI and Monitoring connections carry fixed limits (lock waits 5 s, `max_execution_time` 10 s) and reconnect automatically; the SQL Workspace connection reconnects only on request. If the server refuses extra connections the tool falls back to single-connection mode. The tool's sessions are marked in the Process List; the UI and Monitoring sessions cannot be killed. Cancel is `F9`; `Ctrl+C` stays copy. See ADR-0008.

## Rationale

One connection let a long statement block the whole tool, ran the tool's queries inside the user's transaction, and left Monitoring with gaps. Three connections with one job each remove those problems while keeping the one-server rule that avoids confusion about the active server.

---

# MDBA-0028

**Status:** Accepted (2026-12-06)

## Decision

The application log is made self-describing and measurable. One redacting formatter masks password-like text in every line, so no log call has to remember to. Every line carries a run id and the thread name. A UI-thread stall detector (a 0.1 s heartbeat on the UI thread and a small daemon thread that only reads timestamps and the UI thread's stack) logs stalls longer than 250 ms at `WARNING`, with the stack at `DEBUG`. Loads, actions, and screen changes are timed through helpers that have no parameter for SQL. See `.kiro/specs/_archive/0.9.0/app-logging/`.

## Rationale

"The UI feels slow" could not be diagnosed from a log that held a few lifecycle lines. With timing and stall stacks, the first real runs showed that every return to the Object Browser rebuilt the dependency graph on the UI thread (0.4 s locally, 3.3 s over an SSH tunnel). A watchdog thread was chosen over a timer alone because a timer on the blocked event loop reports a stall only after it ends and cannot say what the loop was doing.

---

# MDBA-0029

**Status:** Accepted (2026-12-07)

## Decision

The UI thread never sends a statement. Every read runs on a worker thread and is handed back to the UI thread, which shows "Loading…" until the data arrives. Reads use `BackgroundLoad` (`ui/background.py`): latest result wins per key, under the connection's guard, stale multi-statement reads stop at `checkpoint()`. Reads the user asked for use the UI connection, background reads (schema merge, dependency graph, Administration grids) the Monitoring connection. A detector in `log_sql` writes a `WARNING` to `app.log` for any statement sent from the UI thread, and the flows tests fail on it. Stopping the sampler and supervisor and closing replaced connections happen on a `mydba-retire` thread. See `.kiro/specs/_archive/0.9.0/workspace-exit-speed/` and `.kiro/specs/_archive/0.9.0/ui-thread-free/`.

## Rationale

Over an SSH tunnel to Aurora (about 330 ms per statement) every statement on the UI thread froze the interface for a round trip: 3.3 s returning to the Object Browser, 5.7 s after connecting, about 3 s opening a table. A DBA expects a slow link to make queries slow, not the keys and the redraw. One worker per connection (not one thread for everything) keeps a slow read on one connection from delaying the others.

---

# MDBA-0030

**Status:** Accepted (2026-12-07)

## Decision

Get the data a screen needs in as few round trips as possible, preferably one. Reads that belong together are combined into one statement (`UNION ALL` of `(kind, name, value)` rows, `SHOW ... WHERE name IN (...)`, subqueries, `GROUP_CONCAT`), with a fallback to separate statements when the server cannot answer the combined one, remembered per connection. Probes that are expected to fail are not used: the statement form is chosen from the server version. Session setup is one statement. The client tracks what it already knows (current database) instead of asking. The multi-statement mode of the connector is not used, because it is a connection-wide flag and the Monitoring connection also runs every Administration load. The number of statements of each load is written to `app.log` (`statements=N`). See `.kiro/specs/_archive/0.9.0/remote-connection-speed/` and `docs/coding-standards.md` (SQL Round Trips).

## Rationale

Over an SSH tunnel to Aurora every statement costs about 330 ms whatever it does. One Monitoring tick sent 10 statements (3.3 s), connecting sent 20, and each SQL Workspace run sent an extra `SELECT DATABASE()`. The application mostly reads, and a few extra rows in one result cost microseconds, so one larger statement is always cheaper than several small ones on a slow link.

---

# MDBA-0031

**Status:** Accepted (2026-12-07)

## Decision

Connection profiles belong to user-defined **groups** (name, colour, order), not to a fixed set of environments. The group list is stored in `profiles.yaml` under `profile_groups`, next to the profiles, with defaults DEV, QA, STAGE, PROD. A profile's `environment` field became `group`; the old key is not read and there is no migration code. Groups are managed in the app (key `G` in the Connection Profiles screen); a rename also renames the profiles, and a profile whose group is empty or undefined is listed under the reserved group `Ungrouped`. See `.kiro/specs/_archive/0.9.0/profile-groups/`.

## Rationale

`mydba` mostly runs on a production tooling server, where every endpoint is PROD, so a fixed environment says nothing. With 20 or more endpoints the DBA groups by cluster, role, or application. The groups are profile data, managed in the profile screen, so they live with the profiles and not in `settings.yaml`.

---

# MDBA-0032

**Status:** Accepted (2026-12-08)

## Decision

SQL is highlighted by one tokenizer and one style table (`utils/sql_tokens.py`), used by the Rich views (`highlight_mysql`) and by the SQL Workspace editor (`SqlTextArea`, `language=None`, tree-sitter highlighting not used). Version comments (`/*!NNNNN ... */`, `/*M!NNNNN ... */`) and optimizer hints (`/*+ ... */`) are executable code and have their own styles. The formatter keeps and formats them itself (`workspace/formatting.py`), because sqlglot drops them and cannot read partition clauses. The SQL log keeps every comment and writes `///` where a `--` or `#` comment ends. See `.kiro/specs/_archive/0.9.0/sql-comments-and-hints/`.

## Rationale

A DBA scans SQL quickly only if it looks the same everywhere, and code copied from a view into the editor must look the same. Showing executable comments as notes hides code (the partitions of a DDL), and a log that strips them shows a statement that differs from what ran. The editor override uses private Textual names (`_build_highlight_map`, `_highlights`); a test fails if an upgrade changes them.

---

# MDBA-0033

**Status:** Accepted (2026-12-08)

## Decision

One keymap for the whole app, declared in one table (`ui/keymap.py`) that builds every screen's bindings; the footer is built from the same bindings, and one reference (`docs/key-reference.md`) lists every key, ours and Textual's. A test fails when the table, the reference or the installed Textual disagree.

Rules: (1) a key with a standard meaning (`Ctrl+Z`, `Ctrl+C`, `Tab`, arrows, `Enter`, `Esc`) is never taken for something else; (2) keys must work in any terminal, so no `Ctrl+Shift+`, `Alt+`, `Shift+F` keys and no `Ctrl+Tab`; (3) letter keys work in both cases; (4) the same letter goes to the same module from every module (`B A M W C`, `S` kept for Settings); (5) the SQL Workspace uses plain function keys (`F1` help, `F2` more actions, `F3` format, `F4` focus, `F5` run, `F6` explain menu, `F7` editor full screen, `F8` results full screen, `F9` cancel, `F10` exit) and menus for the rarer actions; (6) `K` kills a connection or blocker, `Q` kills a query.

## Rationale

Keys had been added one feature at a time (`F7` for EXPLAIN was arbitrary), four Workspace keys were `Ctrl+Shift+` combinations that many terminals never deliver, select all was unreachable, and nothing listed the keys. Function keys never clash with editing and reach the app in every terminal; the cost is that they need `fn` on a Mac laptop, and some Linux terminals use `F1` and `F10` themselves. Tab keys stay Textual's (keys such as `Ctrl+PgUp` are not delivered by many terminals). The footer became two lines (`ui/widgets/key_footer.py`) because the Workspace has 14 entries.

---

# MDBA-0034
**Status:** Accepted (2026-12-09)
## Decision
Everything the user sees can be copied with one key (`G`; `F` saves it to a file; `Ctrl+G` and `Ctrl+S` in the SQL editor, where letters type). Each view builds a copy text next to its display text, from the same data. Views about SQL copy statements closed with `;` and every other line as a `-- ` comment, so the text runs when pasted; views that only inform copy plain text; tables are copied in the `result_format` style, while on screen all tables look alike. The text goes to the app's clipboard, to the terminal with OSC 52 (the one way from a server over ssh or AWS SSM to the user's own clipboard), and to a local tool where one works (`clipboard` setting: `auto`, `osc52`, `local`, `off`). No terminal answers an OSC 52 write, so the app judges from the environment and, in `tmux`, from its options, and says what it did: accepted, sent (unknown), or only in the app's clipboard (a warning), with `F` as the way out.
## Rationale
The tool lives on tooling servers reached over AWS SSM, where no local clipboard tool can reach the user's machine, and a DBA pastes SQL and details into tickets and the Workspace all day. Showing the real state in the message beats a promise the app cannot keep. The copy text is built where the display text is built, so the two cannot drift; the copy actions are named `copy_view` and `save_view` because Textual's `Screen.action_copy_text` is `Ctrl+C`. Mouse selection is out of scope (keyboard first), and `Ctrl+F` stays free for a future search.
---

# MDBA-0035

**Status:** Accepted (2026-12-14)

## Decision

The in-app help is a set of Markdown files in the package (`src/mydba_tui/help/<area>/<topic>.md`), one per topic, with YAML front matter and three sections: What it is, Using this view, DBA notes. No help text is written in Python. A view declares its topic with `@help_topic`; `F1` opens a help browser (a big modal, our own, on Textual's `Markdown` widget, not `MarkdownViewer`) at the topic for the focused part of the screen, with a home page, next and previous, history, and a pure-Python in-memory search. Keys in a page come from the key map through a `{keys}` placeholder. Tests make help part of every screen: a declared topic without a file, an invalid or unused file, a tab without a topic, and a key name that is not in the key map all fail. See `.kiro/specs/_archive/0.9.0/contextual-help/` and `docs/help-content-guide.md`.

## Rationale

A DBA needs to know what a view shows and how to read it, in the tool, over ssh, with no browser. Files in the package can be edited by anyone without touching code (a typo, a new tip), as the SQL files are, and ship in the single-file executables. Textual's links are mouse-only, so every keyboard path is ours (list, next and previous, history, related topics, search), which also made `MarkdownViewer` the wrong base. About 100 small files need no search library; an in-memory index builds in milliseconds and adds no dependency. Stale help is the usual failure of in-app help, so the tests and the steering rule (`.kiro/steering/help-content.md`) make a screen change and its help one change.

---

# MDBA-0036

**Status:** Accepted (2026-12-16)

## Decision

The details of every schema (sizes, character set and collation, object counts, storage engines, the largest tables, auto increment usage, grants) are read once for all schemas, in the background, right after the connection is up, and kept in memory (the *schema details cache*). Selecting a schema in the Object Browser draws its page from the cache and sends no statement; `R` clears the cache and reads again, together with the tree and the dependency graph. The read is five aggregate statements for all schemas together (`sql/browser/schema_*.sql`), so the number of statements does not grow with the number of schemas. Only the first statement (the schema header) can fail the load; the others fail on their own and affect only their section. See `.kiro/specs/schema-details/`.

## Rationale

A read per selected schema costs several round trips each time, which is seconds on a slow link, and a DBA moves between schemas quickly. One aggregate read per connection costs about the same as one schema read and then answers every selection at once, in the same way the dependency graph is built once per connection. The price is that the page can be stale until `R`; it shows the time it was read, and sizes are estimates anyway (MySQL caches table statistics). The reads use only `information_schema` and the `mysql` grant tables and never touch table data, in line with the metadata-first rule.

---

# MDBA-0037

**Status:** Accepted (2026-12-16)

## Decision

Replication has one place: the Administration Replication tab. The Monitoring Replication sub-tab, its sampler read and its help topic are removed, so a Monitoring tick sends no replication statement. The tab has sub-tabs: General (graph, findings, channel summary, replication clients, binary logs, server GTID sets, Galera/PXC) and one per channel (`channel: <name>`, in the channel's colour), added and removed as channels appear and go. The clients that read the binary log come from the `performance_schema` thread list (command `Binlog Dump` or `Binlog Dump GTID`), with encryption, compression and bytes from `status_by_thread` for those threads only, and are marked as a MySQL replica only by a unique host or by one client and one `SHOW REPLICAS` row left over; they do not come from `SHOW REPLICAS`. The lag graph has one line per channel; its window is fixed (dot columns times the refresh interval, recomputed only on a resize or an interval change); samples are placed by time and joined up to 1.5 intervals, longer pauses and `NULL` are gaps; of equal lines only the first in legend order is visible; the graph is 10 rows high with a y axis of 40 s steps; it fills only while live updates are on or on `R` (no background sampling); the lines stay braille. Findings name the channel, worker or `user@host`, with fixed limits (lag 30 s plus the channel's `SQL_Delay`, backlog 512 MB, relay log 4 GB). The tab stays read-only (`SHOW` and `SELECT`). See `.kiro/specs/replication-channels/`.

## Rationale

A DBA looks for replication in one place, and two views of the same data (a dashboard tab and a cockpit tab) drift apart and cost a statement on every Monitoring tick. A server with several channels needs one line and one block per channel, and a page of many channels is too long, hence the sub-tabs. The thread list shows every binlog reader (CDC tools and `mysqlbinlog` never register with `SHOW REPLICAS`) and the host without a port, and exists on 5.7; a wrong replica mark is worse than none, so ambiguous clients stay unmarked. A window that grows with the samples made the x axis change all the time and a window fixed in time with regular dots gives one dot per tick and a line without breaks. The first design drew equal lines apart; the user checked it in the real app and chose to show only the first of equal lines, because every channel has its own graph. A terminal draws every character with its own font, so the app cannot ship a font for flatter lines; braille stays. No background sampling keeps the tab as cheap as the other Administration tabs.

---

# Future Decisions

New architectural decisions should be appended to this document as development progresses.

Existing accepted decisions should remain unchanged to preserve the historical evolution of the project.
