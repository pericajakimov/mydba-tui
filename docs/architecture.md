# Architecture

## Overview

`mydba` is designed as a modular, keyboard-first terminal application for MySQL database administration.

The architecture prioritizes:

- Simplicity
- Maintainability
- Clear module boundaries
- Extensibility
- Transparency

Every module has a single responsibility and communicates with other modules through well-defined interfaces.

---

# High-Level Architecture

```
+--------------------------------------------------------------+
|                          Textual UI                          |
|                                                              |
|  Header   Footer   Navigation   Screens   Dialogs   Widgets  |
+-------------------------------+------------------------------+
                                |
                                v
+--------------------------------------------------------------+
|                     Application Controller                   |
+-------------------------------+------------------------------+
                                |
        +-----------+-----------+-----------+-----------+
        |           |           |           |           |
        v           v           v           v           v
   Browser     Workspace   Administration Monitoring Connection
     Module       Module        Module        Module     Module
        |           |             |             |          |
        +-----------+-------------+-------------+----------+
                                |
                                v
+--------------------------------------------------------------+
|                       Service Layer                          |
+--------------------------------------------------------------+
                                |
                                v
+--------------------------------------------------------------+
|                     MySQL Connector Driver                   |
+--------------------------------------------------------------+
                                |
                                v
                        MySQL Compatible Server
```

---

# Design Principles

The architecture follows these principles:

- One responsibility per module.
- Loose coupling.
- High cohesion.
- SQL separated from business logic whenever practical.
- UI independent from database implementation.
- Keyboard-first interaction.
- Metadata-first workflow.

---

# Application Layers

## Presentation Layer

Responsible for:

- Rendering the user interface.
- Keyboard handling.
- Screen navigation.
- Dialogs.
- User interaction.

The presentation layer never contains database logic.

---

## Application Layer

Responsible for:

- Coordinating workflows.
- Handling user actions.
- Calling services.
- Managing screen state.

This layer connects the UI with the service layer.

---

## Service Layer

Responsible for:

- Executing SQL.
- Loading metadata.
- Server detection.
- Object inspection.
- Monitoring.
- Export operations.

Business logic belongs here.

---

## Data Access Layer

Responsible for communication with MySQL.

Responsibilities include:

- Opening connections.
- Executing statements.
- Returning results.
- Transaction handling.
- Error propagation.

The rest of the application should never communicate directly with the database driver.

---

# Main Modules

## Connection Manager

Responsible for:

- Profile management.
- Authentication.
- Connection establishment.
- Server capability detection.
- SSL handling.
- SSH tunnel support.

---

## Object Browser

Responsible for browsing database metadata.

Supported objects include:

- Schemas
- Tables
- Views
- Stored Procedures
- Functions
- Events
- Triggers

The Browser never loads table data automatically.

---

## SQL Workspace

Provides an integrated SQL editor.

Responsibilities:

- SQL editing.
- SQL execution.
- Result rendering.
- Query history.
- EXPLAIN support.
- Result exporting.

---

## Administration

Provides operational information about the server.

Examples include:

- Process List
- Users
- Replication
- Variables
- Status
- Locks
- Transactions
- Connections
- Metadata Locks
- InnoDB Status

### Replication modules

Replication has one place, the Administration Replication tab (MDBA-0037). One load
runs on a worker over the Monitoring connection and is split into pure parts, so the
reader, the rules and the page can be tested without a screen:

| Module | Role |
|---|---|
| `sql/admin/replication_*.sql` | The statements: channels (and a legacy form), workers, filters, clients, client status |
| `services/replication.py` | Reader: runs the statements, maps legacy column names, remembers fallbacks per connection (`ReplicationFeatures`), returns `ReplicationInfo` |
| `services/replication_clients.py` | The clients that read the binary log (from the thread list), their status, the bytes rate, the match with `SHOW REPLICAS` |
| `services/replication_findings.py` | Pure: findings and the verdict, with the limits as constants |
| `ui/info_page.py` | `InfoPage` and `Styled`: the block, table and fact helpers shared by the schema page and the replication page (markup for the screen, plain text for the copy) |
| `ui/replication_page.py` | Pure: info to markup and copy text; `render_general`, `render_channel`, GTID lines |
| `ui/replication_graph.py` | Pure: samples, palette, legend, window and y axis for the lag graphs |
| `renderers/chart.py` | `render_sample_chart`: several lines over a fixed time window, `_cell_owner` for a shared cell |
| `ui/screens/administration.py` | `ReplicationView` keeps the widgets and the life cycle: sub-tabs, load, live updates, history, draw |

## Monitoring

Provides lightweight live monitoring.

Designed for operational awareness rather than detailed performance analysis.

The sampler no longer reads replication: a tick sends no replication statement, and the
dashboard has no Replication sub-tab.

---

## Export Framework

Provides a common interface for exporting result sets.

Initial exporters:

- CSV
- TSV
- SQL INSERT
- JSONL

---

## Rendering Engine

Responsible for formatting:

- SQL
- JSON
- Result sets
- Vertical output
- Metadata tables

Rendering rules remain independent of the modules producing the data.

## Help

The in-app help (`F1`) is a set of Markdown files, one per topic, in `help/<area>/`. Each has
front matter (summary, order, keywords, related, parent, keys) and three sections: What it
is, Using this view, DBA notes. `helpsys/topics.py` reads them (a bad file is reported on its
page and never breaks the help), `helpsys/keys.py` fills `{keys}` from `ui/keymap.py`, and
`helpsys/search.py` is an in-memory search index. A screen or view declares its topic with
`@help_topic` (`ui/help_topics.py`); `F1` finds the topic from the focused widget. The browser
is a big modal (`ui/screens/help_browser.py`) over `ui/widgets/help_page.py`. See MDBA-0035 and
`docs/help-content-guide.md`.

---

# Package Organization

```
src/mydba_tui/

    app.py

    browser/
    config/
    connection/
    exporters/
    help/            (help topics: Markdown data files)
    helpsys/         (help topics, placeholders and search)
    logging/
    models/
    monitoring/
    renderers/
    server/
    services/
    sql/
    themes/
    ui/
    utils/
    workspace/
```

Each package has a clearly defined responsibility.

---

# SQL Organization

Whenever practical, SQL statements are stored as standalone SQL files.

Example:

```
sql/

    browser/
    server/
    monitoring/
    admin/
    workspace/
```

Benefits include:

- Easier review.
- Easier optimization.
- Better collaboration between developers and DBAs.
- Cleaner Python code.

Dynamic SQL should only be generated when required.

---

# Logging

Two independent logging systems exist.

## Application Log

Contains:

- Internal events (start, connect, disconnect, reconnect, connection lost).
- Handled errors, one line each, classified by `services/errors.py`.
- Uncaught exceptions with tracebacks, including worker threads.
- Debug information.

## SQL Log

Contains every SQL statement executed against the server.

This includes:

- User SQL.
- Metadata queries.
- Monitoring queries.
- Internal Browser queries.

Each entry records:

- Timestamp.
- Execution duration.
- Source module (e.g. `browser.tables`, `server.detection`, `workspace.execute`),
  followed by `@ui` or `@monitoring` when the statement ran on one of the tool's
  own connections (the SQL Workspace's statements are logged as `workspace...`).
- SQL text collapsed to a single line, with comments kept (`///` marks the end of a `--` or `#` comment).

Multi-line SQL is collapsed into one line for grep-friendly log output; nothing is removed from it.

The SQL log never contains Python logging messages.

---

# Connection Model

One running application instance connects to exactly one server, using three
connections to it (ADR-0008, which supersedes the single-connection rule of
ADR-0002 in part):

| Connection | `program_name` | Used by |
|---|---|---|
| SQL Workspace | `mydba [sql workspace]` | The user's statements. This is the user's session. |
| UI | `mydba [tui]` | Object Browser, Administration detail views and kills, autocomplete, server detection, cancel. |
| Monitoring | `mydba [monitoring]` | Background sampling for Monitoring and all Administration data loading (first load, `R`, live refresh). |

Changing the server requires starting a new application session. Working with
several servers is done by running several application instances.

All three use the same profile, endpoint, SSL settings, SSH tunnel (one tunnel
shared by all three), and init command. A `ConnectionSet`
(`connection/connection_set.py`) owns them. The UI and Monitoring connections
carry fixed limits (lock waits 5 s, `max_execution_time` 10 s) and reconnect
automatically; the SQL Workspace connection reconnects only on request because
it holds the user's session state. If the server refuses a second connection
the tool runs in **single-connection mode**, where every module shares the SQL
Workspace connection behind the guard.

## Connection Use and Threads

- The SQL Workspace runs statements on a worker thread over its own connection.
- **The UI thread never sends a statement** (MDBA-0029). It draws and reads the keyboard;
  every read runs on a worker thread and the result is handed back with
  `call_from_thread`. On a slow link (an SSH tunnel to a cloud server) one statement
  costs a network round trip, so a query on the UI thread freezes the interface for
  that long. A detector in the SQL log layer writes a `WARNING` (`Query on UI thread:
  source=… ms=… screen=…`) to `app.log` for any statement sent from the UI thread.
- Screens read through `BackgroundLoad` (`ui/background.py`): one load per widget and
  key (the latest wins), under the connection's guard, with a `timed` log line. Reads
  the user asked for (open an object, expand a node, a detail dialog, a kill,
  autocomplete) use the **UI connection** (`use="ui"`); background reads (the schema
  merge, the dependency graph, Administration grids) use the **Monitoring connection**.
  A multi-statement read calls `checkpoint()` between statements, so choosing something
  else stops the old read at its next statement. The screen shows "Loading…" (or what
  it already has) until the data arrives.
- Server detection at connect runs on the connect worker (`open_and_detect`), in one
  statement (`sql/server/detection.sql`): identifying variables, session facts, the
  number of replica channels, and the hosts of attached replicas (binlog dump
  threads); separate statements when `performance_schema` cannot answer.
- **Fewest round trips (MDBA-0030).** Reads that belong together are one statement
  with a fallback remembered per connection; replication statements are chosen by
  server version; the UI and Monitoring session limits are one `SET SESSION`. Each
  load line in `app.log` ends with `statements=N`, counted in `log_sql`.
- Replacing or closing connections never waits on the UI thread: the sampler and
  supervisor are only signalled, and a `mydba-retire` thread joins them and closes the
  old set (on a worker, `close` waits for each guard, so nothing closes under a running
  statement).
- A sampler thread and short-lived Administration data-load workers use the Monitoring connection; the sampler keeps Monitoring graphs filled whichever
  screen is shown.
- The MySQL C driver crashes if two threads use one connection at once, so every
  connection is wrapped by a guard (`connection/guard.py`): worker threads wait
  for it, and the UI thread never waits and gets "Connection busy" instead. With
  three connections this only happens in single-connection mode.
- Live timers query only while their screen is shown (`_can_poll()`).

---

# Server Detection

After connecting, the application detects the server capabilities.

Examples include:

- Oracle MySQL
- AWS Aurora
- Percona Server
- Percona XtraDB Cluster
- MariaDB (best-effort)

Features presented to the user depend on detected capabilities.

---

# Configuration

Configuration is divided into:

- Application settings.
- Connection profiles.
- Theme settings.

Configuration should remain human-readable whenever practical.

---

# Extensibility

The architecture should allow future expansion without changing existing modules.

Examples include:

- New exporters.
- Additional monitoring pages.
- New object inspectors.
- Optional MySQL Shell integration.

Future functionality should be added through new modules rather than modifying unrelated components.

---

# Guiding Principle

The architecture should remain understandable to both Python developers and experienced MySQL DBAs.

Every major component should have a clear purpose, minimal dependencies, and a well-defined responsibility.
