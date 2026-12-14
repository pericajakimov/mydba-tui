# Coding Standards

## Purpose

This document defines the coding standards for the `mydba` project.

The primary goal is to produce code that is easy to read, easy to review, easy to maintain, and approachable for both experienced Python developers and MySQL DBAs who may not have a software engineering background.

Consistency is considered more important than personal coding preferences.

---

# Design Principles

The codebase should be:

- Simple
- Explicit
- Readable
- Modular
- Predictable
- Easy to debug

Whenever multiple implementations are possible, choose the one that is easiest to understand.

---

# Python Version

The project targets:

```
Python 3.12+
```

Language features should follow modern Python best practices while avoiding unnecessary complexity.

---

# Type Hints

Type hints are required throughout the project.

Example:

```python
def load_tables(schema: str) -> list[Table]:
    ...
```

Functions should always declare:

- Parameter types
- Return type

---

# Dataclasses

Simple data containers should use `dataclass`.

Example:

```python
@dataclass(slots=True)
class TableInfo:
    name: str
    rows: int
    data_size: int
```

Business logic should remain outside dataclasses whenever practical.

---

# Documentation

Public modules, classes and functions must contain Google-style docstrings.

Example:

```python
def connect(profile: Profile) -> Connection:
    """Open a database connection.

    Args:
        profile: Connection profile.

    Returns:
        Established database connection.
    """
```

Private helper functions may omit docstrings when their purpose is obvious.

---

# Naming Conventions

Use descriptive names.

Examples:

Good:

```python
load_table_metadata()

render_json()

calculate_fragmentation()
```

Avoid abbreviations unless they are universally understood.

Bad:

```python
ltm()

doStuff()

calc()
```

---

# Variables

Variable names should clearly describe their purpose.

Examples:

```python
connection
selected_table
result_rows
fragmentation_percent
```

Avoid meaningless names such as:

```python
x
tmp
obj
foo
```

unless used as very short-lived loop variables.

---

# Constants

Constants should use uppercase.

Example:

```python
DEFAULT_PAGE_SIZE = 100

DEFAULT_REFRESH_INTERVAL = 3
```

Magic numbers should be avoided.

---

# Imports

Imports should be grouped as follows:

1. Standard library
2. Third-party packages
3. Project modules

Example:

```python
from pathlib import Path

from textual.app import App

from mydba_tui.connection import ConnectionManager
```

Avoid wildcard imports.

---

# Functions

Functions should do one thing.

If a function requires extensive comments to explain what it does, it is probably too large.

Prefer many small functions over one very large function.

---

# Classes

Classes should represent cohesive responsibilities.

Large "god objects" should be avoided.

A class should have one primary purpose.

---

# Module Organization

Each module should contain closely related functionality.

Avoid modules containing unrelated utility functions.

Typical module size should remain manageable.

---

# Separation of Responsibilities

The following responsibilities should remain separate:

- UI
- Business logic
- SQL execution
- Rendering
- Export
- Configuration

Mixing responsibilities should be avoided.

---

# SQL

Whenever practical, SQL statements should be stored in dedicated `.sql` files.

Example:

```
sql/browser/table_info.sql
```

Python code should load SQL from these files rather than embedding long SQL strings.

Dynamic SQL should only be generated when required.

---

# SQL Logging

Every SQL statement executed against the server must be written to the SQL log.

Each SQL log entry contains:

- Timestamp
- Execution duration
- Source module identifier (e.g. `browser.tables`, `server.detection`)
- SQL text collapsed to a single line

The source module helps identify which functionality generated the query.

Multi-line SQL is collapsed (all whitespace replaced with a single space) before writing to ensure one entry per line. Nothing else is changed: comments, version comments and hints stay, and `///` is written where a `--` or `#` comment ends. (Header comments of the app's own `.sql` files are removed earlier, in `sql_loader`, before the statement is sent.)

Example:

```
2024-01-15 10:23:45 | 0.023s | browser.tables | SELECT table_name FROM information_schema.tables WHERE table_schema = 'payments'
```

The SQL log intentionally contains no Python debug messages.

---

# SQL Round Trips

The cost of an action on a remote server (an SSH tunnel to Aurora costs about
330 ms per statement) is the number of statements it sends one after another,
not the work the server does. The application mostly reads, so almost every
read can be shaped to save round trips.

**Rule: always look for a way to get the data a screen needs in as few round
trips as possible, preferably one.**

- Before adding a second statement to a load, check whether the data can come
  in the first: one `SELECT ... UNION ALL ...` with `(kind, name, value)` rows,
  one `SHOW ... WHERE name IN (...)` instead of one `SHOW ... LIKE` per name, a
  scalar subquery, a join, `GROUP_CONCAT`, or a `performance_schema` or
  `information_schema` table that holds the same facts.
- Asking for more data in one statement is better than sending several
  statements for related data, as long as the rows are small. A few hundred
  extra rows cost microseconds; one extra statement costs a round trip.
- Do not decide from one value what to ask next when the next question can be
  answered in the same statement. Probes that are expected to fail (try one
  syntax, fall back to another) are not allowed; choose by the server version.
- Do not send a statement whose answer is already known: the server version,
  the role, and the session facts are read once at connect (`ServerInfo`); the
  current database is tracked by the client.
- Group session setup into one statement (`SET SESSION a = 1, b = 2`).
- Keep a fallback to the separate statements when the combined read needs
  something the server may not have (for example `performance_schema`), and
  remember the choice for the connection.
- The combined statement must give the same values as the separate ones; a
  test compares them on the same fake data.
- Never combine user text with the application's own statements, and do not use
  the multi-statement mode (MDBA-0030).
- A load that sends more than one statement must say why in a comment. The
  `statements=N` count in `app.log` shows regressions.

---

# Error Handling

Errors should be handled explicitly.

Avoid broad exception handling.

Preferred:

```python
except DatabaseError:
```

Avoid:

```python
except Exception:
```

unless re-raising after logging or during application shutdown.

## Services raise, views report

- **Services do not hide failures.** A failed query is raised
  (`mysql.connector.errors.Error`). Returning `[]` or `None` on failure is not
  allowed, because the view could then not tell "nothing to show" from "could
  not look". An empty result always means the query worked.
- **Optional reads** (a probe with a fallback, or extra detail that may be
  denied) may degrade, but only for access and unavailable errors, and must log
  them. A lost connection is always raised.
- **Views classify at the UI boundary.** One final `except Exception` per load
  path calls `report_view_error()` (`ui/errors.py`), which classifies with
  `services/errors.classify()`, logs, and handles a lost connection. Render the
  result with `error_markup()`; for action failures use `notify_failure()`.
- **Never build error markup by hand** (`f"[red]Error: {e}[/red]"`): server
  text must be escaped, and the category, errno, and hint must be consistent.
- **Live timers** must check `_can_poll()` before querying: their screen must
  be visible, the connection not lost, and not busy. Textual keeps timers
  running on hidden screens.
- **Connections have roles** (ADR-0008): `app.workspace_connection` for the
  user's statements, `app.db_connection` for the UI thread, and
  `app.monitoring_connection` for background work (the sampler and Administration data-load workers). Never run user SQL on the UI or Monitoring connection, and never
  run tool queries on the Workspace connection (except in single-connection
  mode, where `db_connection` points at it).
- **Every connection is guarded** (`connection/guard.py`). Worker threads must
  hold `conn_result.guard.hold()` for the whole unit of work; the UI thread
  never waits and gets `ConnectionBusyError` instead. Never touch widgets from a
  worker thread; use `call_from_thread`.

---

# Loading data in the UI

The UI thread never sends a statement (MDBA-0029); the detector in `log_sql` writes a
`WARNING` to `app.log` when one does. Read with `BackgroundLoad`:

```python
self._load = BackgroundLoad(self, "browser.object")      # source: the same name as log_sql
self._load.start(
    lambda conn: fetch_things(conn, schema),               # worker thread: connection only
    self._on_done,                                         # UI thread: show the data
    self._on_fail,                                         # UI thread: report_view_error(..., role=self._load.role)
    use="ui",                                              # "ui" for what the user asked for, "background" otherwise
    key="object",                                          # same key: latest wins
)
```

- Show `LOADING` or `loading("name")` first; keep the old data until the new data arrives.
- A fetch with several statements calls `checkpoint()` between them so a replaced load
  stops early; it never touches a widget and returns plain data.
- A load that finished after the user moved on is dropped (`is_attached`, the key, and
  your own selection check).
- Tests: use `LatentConnection` (`tests/ui/latent.py`) and the `ui_thread_queries`
  fixture, and assert both are empty for the flow.

---

# Help topics

Every screen, tab and detail window has a help topic (`src/mydba_tui/help/<area>/<topic>.md`).
Declare it on the class with `@help_topic("area/topic", fallback="area/panel")`; a view whose
topic depends on its state defines `help_topic_id()` and declares every id it can return.
Write the topic in the same change (three sections: What it is, Using this view, DBA notes;
keys come from `{keys}`, never typed in a table). The completeness tests fail for a declared
topic without a file, an invalid or unused file, and a tab without a topic. Rules and an
example: `docs/25-help-content-guide.md`.

---

# Logging

Application logging should use the standard logging framework.

Do not use:

```python
print()
```

for debugging.

Application logs and SQL logs are intentionally separate.

- **Never put SQL, row data, or credentials in the application log.** SQL goes to
  the SQL log (`log_sql`). The `app.log` formatter masks password-like text as a
  safety net, but do not rely on it.
- **Time loads with `timed()`** (`mydba_tui.logging.timing`), using the same
  source name you pass to `log_sql`:

  ```python
  with timed("browser.tables", "ui") as load:
      rows = get_tables(conn)
      load.rows = len(rows)
  ```

  Fast loads write at `DEBUG`, slow or failed ones at `INFO`. Use
  `worker_span(name)` around a worker's blocking call. The helpers have no
  parameter for SQL on purpose.
- **Action lines** (kill, export, live, interval, theme) use the helpers in
  `mydba_tui.logging.actions`; one `INFO` line per action.
- **Screens** use the `LoggedScreen` mixin (`logging/nav.py`) so screen changes
  are timed. Do not define handlers named `_on_screen_resume`,
  `_on_screen_suspend`, or `_on_unmount` on a screen that uses it.
- **Logging never changes behavior.** No extra query, no blocking work on the UI
  thread, and no use of a connection or widget from the logging code.

---

# Comments

Code should explain itself whenever possible.

Comments should explain:

- Why something is done.

Comments should not explain:

- What obvious code already says.

Good:

```python
# Aurora reports replica lag differently than traditional MySQL.
```

Bad:

```python
# Increment counter.
counter += 1
```

---

# Formatting

The project should use automated formatting.

Developers should avoid manual formatting discussions.

Formatting tools should be part of the development workflow.

---

# Static Analysis

The project should use static analysis tools throughout development.

The goal is to detect issues before runtime while maintaining readable code.

---

# Testing

Business logic should be testable independently of the UI.

Where practical:

- Database access
- Rendering
- Export
- Monitoring

should be implemented in a way that allows isolated testing.

---

# Performance

Optimize only after measuring.

Prefer readable implementations unless profiling demonstrates a clear need for optimization.

---

# Dependencies

Keep third-party dependencies to a minimum.

Before adding a new dependency, consider:

- Is it actively maintained?
- Does it solve a real problem?
- Can the same functionality be implemented simply within the project?

Every dependency increases maintenance cost.

---

# Backwards Compatibility

Public interfaces should remain stable whenever practical.

Breaking changes should be introduced deliberately and documented clearly.

---

# Design Philosophy

The project follows a pragmatic approach.

Code should be understandable by:

- Python developers
- MySQL DBAs
- Future contributors

Readability and maintainability always take precedence over clever implementations.

---

# Design Principles

The coding standards follow these principles:

- Readability first.
- Explicit over implicit.
- Small focused modules.
- Clear separation of responsibilities.
- Strong typing.
- Consistent formatting.
- Minimal dependencies.
- Easy long-term maintenance.
