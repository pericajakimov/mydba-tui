# Error Handling Polish Requirements

## Goal

When something goes wrong, a DBA should immediately see what failed, why, and
what to do next, in the same way on every screen, without losing the exact
server message. Today errors are handled screen by screen, and a few cases are
confusing or lossy. This spec makes failure handling consistent for lost
connections, missing privileges, and unavailable server features (sys schema,
performance_schema), as listed for Milestone 8 in `ROADMAP.md`.

## Current Behavior (observed in the code)

These are the gaps this spec addresses. They were read from the source, not
reproduced against a server.

1. **No lost-connection handling.** There is no detection of errors such as
   2006 (server has gone away), 2013 (lost connection), or "MySQL Connection
   not available". Each view just prints `Error: <exception>`. Live updates
   keep firing and failing every interval. Nothing tells the user that
   reconnect exists (`X` in the Object Browser, `Ctrl+Shift+X` in the SQL
   Workspace).
2. **Unescaped error text in markup.** Several views render
   `[red]Error: {e}[/red]` without escaping (for example in Administration,
   Replication, Monitoring, and the Object Browser sample data). A server
   message containing square brackets can be misread as Rich markup and garble
   the message or raise a markup error.
3. **Unavailable looks the same as healthy.** Several data sources swallow
   exceptions and return an empty list (for example Metadata Locks when the
   `sys` schema is missing, and the history/statement lookups). The docs even
   describe "empty" as the healthy default, so a DBA cannot tell "nothing is
   blocked" from "this view cannot work here".
4. **Lost detail.** The Object Browser reports `Failed to load schemas.` or
   `Failed to load <category>.` without the server's reason.
5. **Inconsistent wording and placement.** Errors appear as notifications, as
   banner text, or inline, with different prefixes (`Error:`, `Kill failed:`,
   `Connection failed:`), and different timeouts.
6. **Broad exception handling.** About 110 `except Exception` sites exist.
   `docs/16-coding-standards.md` prefers specific exceptions.

## Principles

- **The server's message is never replaced.** `docs/12-security.md` says
  errors are shown as MySQL returned them. This spec only adds a short hint
  next to the original text (errno and message stay visible).
- **Read-only and non-invasive.** No automatic reconnect, retry, or setting
  change.
- **Targets follow MDBA-0024** (MySQL 8.0, 8.4, 9.7+, Percona, Aurora). No code
  is written solely for MySQL 5.7 or MariaDB; unknown errors still show
  cleanly.

## User Stories and Acceptance Criteria

### 1. One way to classify and format an error

As a DBA, I want every failure shown in a consistent format, so that I can read
errors quickly and trust them.

- The system SHALL provide a single error-handling helper that takes an
  exception and returns: a category, the MySQL errno if present, the original
  server message unchanged, and an optional short hint.
- Categories SHALL cover at least: connection lost, access denied or missing
  privilege, object or feature unavailable (missing table, schema, or
  disabled instrumentation), timeout or interrupted, and other.
- Classification SHALL use errno values where available and fall back to the
  exception type or message only for driver errors without an errno.
- WHEN an error is displayed THEN the system SHALL show the original message
  and errno, followed by the hint on a separate line or segment when a hint
  exists.
- All error text shown through Rich markup SHALL be escaped.
- An unrecognized error SHALL be shown with its original message and no hint.

### 2. Lost connection

As a DBA, I want a clear message when the connection drops, so that I know to
reconnect instead of retrying blindly.

- WHEN a query fails with a connection-lost error THEN the system SHALL show a
  "Connection lost" message that includes the original error and names the
  reconnect key for the current screen.
- WHEN a connection-lost error occurs in a live view THEN the system SHALL
  turn live updates off for that view, so it does not keep failing every
  interval, and SHALL say so.
- The system SHALL NOT reconnect automatically.
- WHEN the user reconnects successfully THEN visible views SHALL reload (the
  existing reconnect hook behavior is kept).
- The status bar SHALL reflect that the connection is lost. (Exact wording to
  be settled in design.)

### 3. Missing privileges

As a DBA, I want to know which privilege is missing, so that I can fix access
instead of guessing.

- WHEN the server reports an access error (for example 1044, 1045, 1142, 1143,
  1227) THEN the system SHALL show the original message and, when it can be
  determined from the error, a hint naming what is missing (for example the
  `PROCESS` privilege, or the table or schema denied).
- The hint SHALL NOT suggest running GRANT statements automatically; it only
  informs.
- The behavior SHALL be the same in Administration, Monitoring, and the Object
  Browser.

### 4. Unavailable features vs. empty results

As a DBA, I want "this view cannot work here" shown differently from "nothing
to show", so that I do not misread an empty list as healthy.

- WHEN a view depends on the sys schema or performance_schema and the server
  reports it missing or disabled THEN the system SHALL show an explicit
  "unavailable" state with the reason (for example "sys schema not installed"
  or "performance_schema statement history is disabled").
- WHEN the view is available and there is simply no data THEN the system SHALL
  keep showing the normal empty state (for example no blocked sessions).
- This SHALL apply at least to Metadata Locks, InnoDB Locks, Monitoring locks,
  and the statement-history sections of the detail views. Views that already
  show an "unavailable" note (the Performance grids, InnoDB Status) SHALL use
  the shared helper so the wording is uniform.
- The system SHALL NOT change any server setting to make a feature available.

### 5. Object Browser and other loaders keep the reason

As a DBA, I want load failures to say why they failed.

- WHEN loading schemas, objects, metadata, sample data, or dependencies fails
  THEN the system SHALL show the shared error format (original message plus
  hint) in place of messages that only say "Failed to load".

### 6. Consistent presentation

- Inline views (tables, banners) SHALL show errors using one shared renderer
  (red, `Error` or category label, original message, hint).
- Transient action failures (kill, export, save) SHALL use notifications with
  one wording pattern and one default timeout for errors.
- A connection-lost or access error SHALL never be shown as a bare "Error: ..."
  without its category label.

### 7. No crashes, and logging for diagnosis

- WHEN an unexpected exception occurs while loading data for a view THEN the
  system SHALL show it in that view using the shared format and SHALL NOT crash
  the app or show a Python traceback in the UI.
- Every handled error SHALL be written to the application log with its
  category, errno, source (screen or service), and the original message. The
  full traceback SHALL be logged for the "other" category.
- The application log SHALL actually receive entries. Beyond handled errors it
  SHALL record connection lifecycle events (connect, disconnect, reconnect,
  connection lost) and any uncaught exception, including exceptions in worker
  threads, with a traceback. (Today the log is empty because no code writes to
  it; see design, "Why app.log is empty".)
- Passwords, credentials, and SSH key material SHALL NOT appear in any error
  log entry. Connection keyword arguments are never logged, and the logger
  strips password-like patterns (`password=...`, URL user info) from messages.
  (`utils/obfuscate.py` is for stored passwords and is not used for this.)

### 8. Narrower exception handling on touched paths

- On the data paths this spec changes, broad `except Exception` SHALL be
  replaced by `mysql.connector.errors.Error` (and a final, logged catch at the
  UI boundary only), following `docs/16-coding-standards.md`.
- Sites outside the touched paths are not refactored in this spec.

### 9. Documentation and tests

- `docs/12-security.md` (Error Reporting), `docs/16-coding-standards.md`
  (Error Handling), the Administration doc (unavailable vs empty), `README.md`,
  `ROADMAP.md`, and `CHANGELOG.md` SHALL describe the behavior.
- The classifier, formatter, markup escaping, and the lost-connection
  live-update shutoff SHALL have tests in the existing style
  (`tests/services`, `tests/ui`).

## Out of Scope

- Automatic reconnect, retries, or backoff.
- Changing how SQL Workspace shows errors from the user's own statements (those
  stay exactly as returned by the server, as today).
- Translating or rewriting server messages; a full catalog of MySQL error
  codes. Only a small set of well-known errnos get hints.
- Refactoring every `except Exception` in the code base.
- Connection-profile validation and the credentials prompt flow, except that
  connection failure messages SHALL use the same formatter.
- Alerting, notifications outside the TUI, or error telemetry.

## Open Questions

All six answered 2026-11-29; the design can be written.

1. **Scope of surfaces.** All data-loading surfaces (Administration,
   Monitoring, Object Browser, Connection screens) in this one spec, or start
   with Administration and Monitoring and do the Object Browser later?
   (Recommended: all of them, because the shared helper is the main work and
   per-screen changes are small.)
   Answer: all surfaces, in this one spec (recommended option accepted).
2. **Lost connection behavior.** Show the banner and stop live updates only
   (recommended), or also offer a one-key "Reconnect now" prompt from the
   banner? An automatic reconnect is out of scope because a new session loses
   session variables and any open transaction.
   Answer: banner and stop live updates only; no reconnect prompt (recommended option accepted).
3. **Where hints come from.** A small built-in table of errno to hint text
   (recommended, about 15 well-known codes), or no hints beyond the category
   label?
   Answer: small built-in errno to hint table (recommended option accepted).
4. **Empty vs. unavailable for Metadata Locks and InnoDB Locks.** Show an
   explicit "unavailable" row in the table area when the sys schema is
   missing (recommended), or only a note in the info line?
   Answer: explicit "unavailable" row in the table area (recommended option accepted).
5. **Error notification timeout.** Keep per-site timeouts, or use one default
   for errors (proposed: 8 seconds, 12 for connection errors)?
   Answer: one default for errors, 8 seconds, 12 for connection errors (proposal accepted).
6. **Logging.** Log handled errors to the existing application log (proposed)
   or also to the SQL log? (Recommended: application log only; the SQL log is
   for statements.)
   Answer: application log only (recommended option accepted).
