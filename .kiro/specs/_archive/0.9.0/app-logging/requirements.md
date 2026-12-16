# App Logging Requirements

Status: Approved, 2026-12-06 (open questions answered; see Decisions)

## Goal

`app.log` should answer "what was the app doing, and how long did it take?" for
any moment in a session. Today it records only a few lifecycle lines and
errors, so problems such as "the UI feels slow when leaving the SQL Workspace"
cannot be diagnosed from the log. This spec makes the log detailed enough to
find the cause of a problem without a debugger. It is the first item of version
0.9.0 in `ROADMAP.md`, and `workspace-exit-speed` depends on it.

## Current Behavior (read from the source, not run)

1. **Little is logged.** `log_event` is called only for: application start,
   connect, connection opened, connection lost, reconnect (start, attempt,
   success, give up), mode after give-up, disconnect, tool limits not applied,
   and cancel. `log_error` writes handled errors and crashes.
2. **Nothing about what the user does or how long it takes.** No log line for
   screen changes, data loads in Administration, Object Browser or Monitoring,
   worker start and finish, exports, kills, or settings load and save.
3. **No shutdown line.** `action_quit` exits without a log entry, so a clean
   exit cannot be told from a crash or a killed process.
4. **No timing outside SQL.** `sql.log` has the duration of each statement, but
   nothing records how long a screen took to open, close, or draw, or whether
   the UI thread was blocked.
5. **No thread name in the line format.** Lines from worker threads cannot be
   told from UI-thread lines.
6. **`DEBUG` adds almost nothing.** The default level is `INFO`, but few
   `debug` calls exist. (`app.log` also uses a plain `FileHandler` with no
   rotation; that stays as it is, see Out of Scope.)
7. **No session boundary.** A new run appends to the same file with no marker
   or run id, and no record of the environment (version, Python, Textual,
   terminal size, settings in effect).

## Principles

- **`app.log` never contains SQL or data.** SQL stays in `sql.log`
  (`docs/12-security.md`). No row values, no passwords, no connection keyword
  arguments. Object names (schema, table) are allowed because they are
  metadata, but never statement text.
- **Logging never changes behavior.** It adds no queries, no connections, and
  no blocking work on the UI thread. A logging failure (disk full, no
  permission) must not crash the app or slow it down.
- **Respect the shared-connection rules.** Logging code never touches a MySQL
  connection or a widget from a worker thread.
- **One way to log.** Use the standard `logging` module through the existing
  `mydba.logging` helpers (`docs/16-coding-standards.md`), not `print`.
- **Cheap when off.** `DEBUG` lines must cost almost nothing at `INFO`.

## User Stories and Acceptance Criteria

### 1. A readable, self-describing log

As a DBA reporting a problem, I want the log to show when a run started and what
it ran on, so that one file explains the context.

- WHEN the app starts THEN the system SHALL write a start block with: a short
  run id, mydba version, Python version, Textual and mysql-connector versions,
  operating system, terminal size, theme, and the log and SQL-log settings.
  It SHALL NOT include profile passwords or any credential.
- Every line SHALL carry the run id, the level, the logger name, and the thread
  name (`MainThread` or the worker name).
- WHEN the app exits normally THEN the system SHALL write a stop line with the
  run duration. A missing stop line then means a crash or kill.
- Rotation is NOT part of this spec (decided 2026-12-06). The file keeps
  growing as today; rotation, with a configurable size and file count, is
  added later if it turns out to be needed (see Out of Scope).

### 2. Navigation and screen timing

As a DBA, I want the log to show where I went and how long each switch took, so
that slow screens can be found.

- WHEN a screen is pushed, popped, or switched THEN the system SHALL log the
  screen name and the time from the request until the screen is shown (mounted
  and first rendered) at `INFO`.
- WHEN a screen is left THEN the system SHALL log the time spent closing it
  (unmount and any cleanup), so the cost of leaving the SQL Workspace is
  visible.
- Switching tabs inside Administration, Monitoring, and the Object Browser SHALL
  log the tab name and the time to show it, at `DEBUG`.

### 3. Data loads

As a DBA, I want each load to show its source, how long it took, and how it
ended, so that I can tell a slow query from a slow UI.

- Every Administration, Object Browser, and Monitoring data load SHALL log a
  start and a finish line at `DEBUG`, and ONE summary line at `INFO` only when
  it takes longer than a threshold (default 500 ms) or fails.
- A load line SHALL include: source name, connection role (workspace, ui,
  monitoring), thread, duration, row count (not rows), and the result
  (`ok`, `empty`, `unavailable`, `error`).
- The load duration in `app.log` and the statement duration in `sql.log` SHALL
  use the same source name so that the two files can be compared.

### 4. UI thread stalls

As a developer, I want to know when the UI thread was blocked, so that "the UI
feels slow" turns into a measurable fact.

- The system SHALL detect UI-thread stalls and log a `WARNING` with the stall
  length and, when known, the last screen and action, whenever the event loop
  does not respond for longer than a threshold (default 250 ms).
- The detector SHALL only measure time on the UI thread. It SHALL NOT touch a
  database connection or a widget from another thread.
- The detector SHALL be active at `INFO` and above and cost no more than one
  lightweight timer and one small sleeping thread that only reads timestamps
  (design decision 3). At `DEBUG` it SHALL also log the UI thread's Python
  stack during a stall.

### 5. Actions worth recording

As a DBA, I want important actions in the log, so that I can reconstruct what
happened.

- The system SHALL log at `INFO`: connect and disconnect, reconnect, kill
  (session id and result, never the statement), cancel, export start and finish
  (format, row count, duration, target file path, result), settings load and
  save (which file, which keys changed, never values that are secrets), theme
  change, and the live-update interval change.
- The system SHALL log at `INFO` when a live update is switched on or off and
  when it is stopped because a connection was lost.
- Worker start and finish SHALL be logged at `DEBUG` with the worker name and
  duration.
- Existing lines (connect, reconnect, errors, crashes) SHALL keep their wording
  where possible, so earlier habits and greps keep working.

### 6. Levels and configuration

As a DBA, I want to choose how much is logged, so that I get detail only when I
need it.

- `WARNING` SHALL record only handled errors, stalls, and crashes.
- `INFO` (default) SHALL record the lines in stories 1, 2, 5, slow or failed
  loads from story 3, and stalls from story 4.
- `DEBUG` SHALL add every load, every tab switch, worker lifecycle, and the
  detail needed to follow one action from key press to result.
- The existing `log_level` setting SHALL keep working. The slow-load threshold
  (500 ms) and the stall threshold (250 ms) SHALL be named constants; they
  become settings later through `settings-editor` (0.11.0).
- The `mydba` command SHALL accept `--log-level LEVEL` (DEBUG, INFO, WARNING,
  ERROR) to override `log_level` for one run without editing `settings.yaml`.
  The override is not saved.
- `docs/13-configuration.md` and the `settings.yaml` comments SHALL describe
  what each level records.

### 7. Safety

- Error and event text SHALL be passed through the existing redaction step
  (`redact`) before it is written.
- A test SHALL check that SQL text, a password, and a connection argument
  passed through the logging helpers never appear in `app.log`.
- A failure to open or write the log file SHALL be swallowed after one warning
  on stderr and SHALL NOT stop the app.

### 8. Documentation and tests

- `docs/12-security.md` (Application Logging), `docs/13-configuration.md`
  (Logging Configuration), `docs/16-coding-standards.md` (Logging),
  `CHANGELOG.md`, and `docs/21-project-status.md` SHALL describe the behavior.
- The logging helpers, rotation, redaction, thread name, the stall detector, and
  the load and screen timing helpers SHALL have tests in the existing style.

## Out of Scope

- Sending logs anywhere (no telemetry, no remote logging).
- A log viewer inside the app. (Could be a later spec; the file is plain text.)
- Log rotation (size and file count as settings). Deferred on purpose; add it
  later if `app.log` grows too large in daily use.
- Changing `sql.log` format or content.
- Fixing the slowness. That is `workspace-exit-speed`; this spec only makes it
  measurable.

## Decisions (2026-12-06)

1. **Run id in every line:** yes, 6 characters, so one run can be grepped out.
2. **Rotation:** skipped for now; later, with size and count as settings.
3. **Thresholds:** constants now, settings later (`settings-editor`).
4. **`--log-level` option:** yes, not saved.
5. **Stall detector:** active at `INFO` and above.
