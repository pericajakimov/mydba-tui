# Error Handling Polish Design

Implements `requirements.md` in this folder (stories R1 to R9). Status: approved
2026-11-29 (SQL Workspace addition accepted; app log fix added).

## Overview

Add one classifier, one formatter, and one reporting path, then route every
data-loading surface through them:

```
mysql.connector error  ->  classify()  ->  DbError (category, errno, original
                                           message, hint, source)
                                              |
            +---------------------------------+-------------------------+
            |                                 |                         |
     render (inline/banner)             notify (toast)          log (app log)
            |
   connection lost? -> App.mark_connection_lost(): status bar, stop live updates
```

The server's message is always shown unchanged. The hint is added next to it,
never in place of it (`docs/12-security.md`, Error Reporting).

## Architecture Fit

- **`src/mydba_tui/services/errors.py`** (no Textual imports): `ErrorCategory`,
  `DbError`, `classify()`, the errno/hint table, `redact()`. Services and UI
  both import it.
- **`src/mydba_tui/ui/errors.py`**: `error_markup()`, `notify_error()`,
  `notify_failure()`, `reconnect_hint()`, and the timeout constants. Rich/Textual
  details live here so the service layer stays UI-free.
- **`src/mydba_tui/logging/app_log.py`**: gains `log_error(err, exc)`, writing to
  the application log (decision: application log only, requirements Q6).
- **`app.py`**: `connection_lost` state, `mark_connection_lost()`, reset in
  `apply_connection()`.
- **Views and services** are changed to use these, listed below.

No new dependencies. Reuses `mysql.connector.errors` (already a dependency).

## `services/errors.py`

```python
class ErrorCategory(StrEnum):
    CONNECTION_LOST = "connection_lost"
    ACCESS_DENIED = "access_denied"
    UNAVAILABLE = "unavailable"      # missing object/feature, disabled instrumentation
    TIMEOUT = "timeout"              # interrupted, max_execution_time, lock wait timeout
    OTHER = "other"

@dataclass(frozen=True, slots=True)
class DbError:
    category: ErrorCategory
    errno: int | None
    sqlstate: str            # "" when unknown
    message: str             # the original server/driver message, unchanged
    hint: str                # "" when there is none
    source: str              # where it happened, e.g. "administration.locks"
    exc_type: str            # exception class name, for logs and OTHER display

def classify(exc: BaseException, source: str = "") -> DbError: ...
def redact(text: str) -> str: ...
```

### Classification rules

1. If the exception is a `mysql.connector.errors.Error`, use `errno` and
   `sqlstate`. The original message is `exc.msg` when set, otherwise `str(exc)`.
   Using `msg` avoids doubling the "errno (sqlstate):" prefix the driver adds in
   `str(exc)`; the formatter prints errno itself.
2. Look the errno up in the table below. First match wins.
3. If there is no errno (driver errors and Python socket errors), match on the
   exception type and a short list of known messages:
   - `BrokenPipeError`, `ConnectionResetError`, `ConnectionAbortedError`,
     `TimeoutError` on a socket, and messages beginning with
     `MySQL Connection not available` or containing `Lost connection to` or
     `server has gone away` map to `CONNECTION_LOST`.
4. Everything else is `OTHER` with no hint. `classify` never raises, even for
   odd exceptions (empty message, bytes message).

### errno table (small, about 25 codes)

| Category | errno | Meaning | Hint |
|---|---|---|---|
| CONNECTION_LOST | 2002, 2003, 2006, 2013, 2055, 1053, 1927, 4031, 1152 | cannot connect, server gone away, connection lost, shutdown, killed, idle timeout, aborted | "The connection to the server was lost." (4031: "The server closed an idle connection.", 1927: "This connection was killed.") |
| ACCESS_DENIED | 1044, 1045, 1130, 1698, 3118, 1820 | access/login errors | per code, short ("Check the account and host."; 3118 "The account is locked."; 1820 "The password must be reset.") |
| ACCESS_DENIED | 1227 | needs a privilege | parsed: "Needs the PROCESS privilege." (see below) |
| ACCESS_DENIED | 1142, 1143, 1370 | command denied on table, column, or routine | parsed: "Missing SELECT on `sys`.`x`." |
| UNAVAILABLE | 1049, 1146, 1109 | unknown database or table | sys or performance_schema variants (below) |
| UNAVAILABLE | 1356 | view references invalid objects | "The view cannot be used here (a table it needs is missing or not accessible)." |
| UNAVAILABLE | 1054, 1193 | unknown column or system variable | "Not available on this server version." |
| TIMEOUT | 1317, 3024, 1205 | interrupted, max_execution_time exceeded, lock wait timeout | "The statement was interrupted or exceeded a time limit." |

Messages for these are taken from MySQL, so `1227` and `1142` messages are parsed
with narrow regexes:

- 1227: `you need \(at least one of\) the (.+?) privilege\(s\)` gives
  "Needs the `<X>` privilege." This is the same text the InnoDB Status tab
  already uses ("requires the PROCESS privilege"); that module is moved onto
  `classify` (see below).
- 1142/1143/1370: `^(\w+) command denied to user .* for (table|column|routine) '(.+?)'`
  gives "Missing `<command>` on `<object>`."
- 1049/1146/1109 hints depend on the object named in the message: containing
  `sys` gives "The sys schema is not installed or not visible to this user.";
  containing `performance_schema` gives "performance_schema is disabled or the
  table is missing."; otherwise no hint.

If a regex does not match, the hint is empty and only the original message
shows. Nothing is guessed.

### Redaction

`redact(text)` is used only for the application log. It replaces
`password=<value>`, `passwd=<value>`, `pwd=<value>` (any case, up to the next
whitespace or `;`/`&`) and `scheme://user:pass@` user info with `***`. It does
not alter strings shown in the UI, which stay original.

## `logging/app_log.py`

Gains `log_error(err, exc)` and the lifecycle and crash logging described under
Logging (R7) below.

## `ui/errors.py`

```python
ERROR_TIMEOUT = 8
CONNECTION_ERROR_TIMEOUT = 12

def error_markup(err: DbError, *, reconnect: str = "") -> str
def notify_error(widget, err: DbError, *, context: str = "") -> None
def notify_failure(widget, action: str, exc: BaseException, source: str = "") -> DbError
def reconnect_hint(screen) -> str
```

### Format

Inline and toast use the same pieces:

```
✖ <Label> (errno N): <original message>
  → <hint>
  → <reconnect hint, connection lost only>
```

Labels: `Connection lost`, `Access denied`, `Unavailable`, `Timed out`, `Error`.
The `(errno N)` part is omitted when there is no errno. The message goes
through `rich_escape`. Hint lines are dim. Example:

```
✖ Access denied (errno 1227): Access denied; you need (at least one of) the PROCESS privilege(s) for this operation
  → Needs the PROCESS privilege.
```

### Toasts

`notify_error` calls `widget.notify(message, title=<Label>, severity="error",
timeout=ERROR_TIMEOUT or CONNECTION_ERROR_TIMEOUT)`. `notify_failure("Kill
failed", exc)` classifies, logs, and shows `"<action>: <message>"` with the
same timeouts and returns the `DbError`. It accepts non-DB exceptions too
(`OSError` from export or save), so action failures share one pattern
(requirement 6); those classify as `OTHER` with the message as is.

### Reconnect hint

`reconnect_hint(screen)` returns the key for the current screen:

| Screen | Hint |
|---|---|
| Object Browser | "Press X to reconnect." |
| SQL Workspace | "Press Ctrl+Shift+X to reconnect." |
| Administration, Monitoring | "Press X to reconnect." (new binding, below) |
| Anything else | "Reconnect from the Object Browser (X)." |

## Lost connection handling (R2)

### App state

`MydbaApp` gets:

- `connection_lost: bool = False`.
- `mark_connection_lost(err)`: sets the flag, logs once (not per failed query),
  and updates the status bar text to `"[red]● Connection lost[/red]  <previous
  status>"`. The original status string is kept in `_connection_status_ok` so it
  can be restored. It pushes the new text into every mounted `StatusBar`
  (`self.screen.query(StatusBar)`) and the screens' existing `_sync_status_bar`
  keeps working because it reads `app.connection_status`.
- `apply_connection()` resets `connection_lost = False` and rebuilds
  `connection_status` as today.

### Views

A shared `report_view_error(view, exc, source)` helper (in `ui/errors.py`) does:

1. `err = classify(exc, source)`; `log_error`.
2. If `CONNECTION_LOST`: `app.mark_connection_lost(err)`, stop the view's live
   updates if on, and notify "Live updates stopped: connection lost." once.
3. Return `err` so the view renders it.

Live views (`LiveTableView` and its subclasses incl. `PerfGridView`,
`ReplicationView`, `InnoDbStatusView`, the Monitoring sub-views) each have a
`_stop_live()` (timer stop, `_live = False`, status line refresh). Their timer
callbacks also return early while `app.connection_lost` is true, which covers
background views. `R` always tries again (a user may have fixed the network or
reconnected from elsewhere), but live mode stays off until the user turns it on.

On a lost connection, table views keep their last rows visible and show the
error in the info line, so the DBA can still read or copy them. For access or
unavailable errors the table is cleared (below).

### New `X` binding and reload after reconnect

`AdministrationScreen` and `MonitoringScreen` get `Binding("x", "reconnect",
"Reconnect", key_display="X")` calling `self.app.reconnect()`. Existing
`reconnect()` and `_on_reconnect_success()` stay as they are. Their post-reconnect
hook is extended: `_on_reconnect_success` already calls `reload_after_reconnect`
or `on_screen_resume` on the top screen; both screens get a
`reload_after_reconnect()` that forces a refresh of the active tab (Administration:
the active pane's views call `action_refresh()`; Monitoring: `_sample_all()`).
Today their `on_screen_resume` does not reload views, which is why a recovered
connection would otherwise leave stale errors on screen. Implementation checks
that `X` conflicts with no existing view binding (none found in a read of the
Administration and Monitoring bindings, to be confirmed by a test).

### SQL Workspace

User statement errors stay exactly as returned (out of scope). One addition,
flagged for your confirmation: when the error classifies as `CONNECTION_LOST`,
`_append_error` also calls `app.mark_connection_lost(err)` and appends one
dim `→ Press Ctrl+Shift+X to reconnect.` line under the original message. The
server text is untouched, and the status bar becomes accurate.

## Unavailable vs. empty (R4)

### Rule

Services stop converting failures into empty results. A query failure is raised
(`mysql.connector.errors.Error`), and the view decides. Empty results mean "the
query worked and returned nothing".

### `LiveTableView`

`action_refresh` catches `Exception` at the UI boundary and calls
`report_view_error`. Then, by category:

| Category | Table | Info line |
|---|---|---|
| CONNECTION_LOST | keep last rows | `error_markup` with reconnect hint |
| ACCESS_DENIED, UNAVAILABLE | cleared, one placeholder row (`__unavailable__` key) | `error_markup` |
| TIMEOUT, OTHER | keep last rows | `error_markup` |

The placeholder row shows `unavailable` (dim yellow) in the first column and the
hint or message in the next, other cells empty. Because its key is not in
`_items`, `_selected_item()` returns `None`, so `Enter`, `k`, and `W` do nothing
on it. The info line is changed from `height: 1` to `height: auto; max-height: 4`
so a hint line is visible.

Applies to: `LocksView`, `MetadataLocksView`, `UsersView`, `ProcessListView`,
`ConnectionsView`, `TransactionsView`, `PerfGridView` subclasses.

### Service changes (stop swallowing)

| Service | Today | Change |
|---|---|---|
| `metadata_locks.fetch_metadata_lock_waits` | `except Exception` returns `[]` | remove the catch; error propagates |
| `locks.fetch_lock_waits` | same | same |
| `users.fetch_users`, grants lookup | same | same; the grants modal shows `error_markup` inside the modal |
| `performance.fetch_view`, `fetch_breakdown` | returns `GridData(available=False)` | keep `GridData`, add `error: DbError | None`; `PerfGridView` shows `error_markup` instead of a generic note |
| `transactions.fetch_statement_history` | returns `[]` on error | returns `StatementHistory(entries, error)`; `_render_statement_history` shows `error_markup` for an error and the existing "no statements" text for an empty success |
| `monitoring.fetch_snapshot` and helpers | returns unavailable `Snapshot` on any error | `Snapshot` gets `error: DbError | None`; helper reads for optional metrics (history list length, variables) keep their current -1/`{}` degradation but only for ACCESS_DENIED and UNAVAILABLE; connection-lost re-raises |
| `dependencies.*` enumerations | `except Exception` returns `[]` | propagate: a silently incomplete graph looks complete |
| `browser.fetch_index_sizes`, `fetch_table_grants` | swallow privilege errors | catch only `mysql.connector.errors.Error`; ACCESS_DENIED returns an explicit unavailable result shown in the panel; other categories propagate |

On the touched paths `except Exception` becomes `except mysql.connector.errors.Error`
in services (R8). UI boundaries keep one final `except Exception` that goes
through `report_view_error`, which logs the traceback for `OTHER`.

Empty "statement history" cannot be told apart from a disabled
`events_statements_history` consumer without an extra query, so that text stays
as today (documented in `docs/07-administration.md`); an actual error (for
example denied access to `performance_schema`) is now shown.

### `InnoDbStatus` (already built)

`_reason(exc)` is changed to build its text from `classify(exc)`: the hint when
there is one, otherwise the original message truncated as today. The strings it
produced before ("requires the PROCESS privilege", "access denied") are kept so
`is_privilege_reason` and the existing tests stay valid. The tab itself already
renders per-part unavailable states.

## Object Browser and other loaders (R5)

Replace the generic notifications in `main_workspace.py`
(`Failed to load schemas/objects/<category>`, sample data `Error: {e}`,
dependency graph) with `notify_failure(self, "Failed to load schemas", exc,
"browser.schemas")` and the shared inline markup for sample data. The connection
screens (`profiles.py`, `app.py` `Connection failed` / `Reconnect failed`) use
`error_markup` for the message body. The credentials-prompt path for errnos 1044,
1045, and 1698 is unchanged.

## Consistent presentation (R6)

Sites converted to `notify_failure`: the four `Kill failed:` notifications, and
the workspace save, load, export, format, and save-log failures. Toasts for
validation messages ("Name is required.") are not errors from the server and are
left alone.

## Logging (R7)

### Why app.log is empty

Investigated 2026-11-29:

- The logging setup works. `setup_app_logging()` is called at startup, creates
  `~/.config/mydba/logs/app.log`, and a probe warning written to the `mydba`
  logger lands in the file (checked with a temporary HOME).
- Nothing writes to it. There is no `logging.getLogger(...)` call anywhere
  outside the setup function, so the file stays empty. The single line in your
  file (`[INFO] mydba: Application started`, 2026-07-20) came from an early
  version; that message no longer exists in the code.
- The configured level is `WARNING`, which would hide INFO events even if they
  were written.
- Many failures are swallowed by `except Exception: pass` (about 110 sites), so
  there was never a place that reported them.

So this is a missing-instrumentation problem, not a broken handler.

### Fix

1. **Handled errors:** `report_view_error` and `notify_failure` call `log_error`
   (below). This alone puts every handled failure in the log.
2. **Lifecycle events at INFO:** application start (version, config dir),
   connect (profile name, vendor, server version, never credentials),
   disconnect, reconnect started and finished, and connection lost. Written from
   `app.py` (`_setup_logging`, `apply_connection`, `disconnect`, `reconnect`,
   `mark_connection_lost`).
3. **Uncaught exceptions:** `main()` installs `sys.excepthook` and
   `threading.excepthook` (covers `@work(thread=True)` workers and the SQL
   Workspace thread) that log the traceback at ERROR to `mydba.crash`, then call
   the previous hook. Textual's own error screen is unchanged.
4. **Default level:** the default `log_level` for new settings files becomes
   `INFO` so lifecycle lines are visible by default (low volume: a few lines per
   session plus errors). An existing `settings.yaml` that explicitly says
   `WARNING` keeps working and still gets handled errors and crashes (WARNING
   and above); the settings comment describes the levels.
5. **Regression test:** a test configures logging against a temporary config
   directory and asserts a record reaches `app.log`, so the log cannot silently
   go dark again. A second test asserts that each lifecycle call emits a line.
6. **Visibility:** `docs/13-configuration.md` and the README documentation map
   state where the log lives and what it records.

### `log_error`

```python
def log_error(err: DbError, exc: BaseException | None = None) -> None
```

Logger `mydba.errors`. One line:
`source=<source> category=<c> errno=<n> sqlstate=<s> message=<redacted, one line, max 500 chars>`.
Known categories log at WARNING; `OTHER` logs at ERROR with `exc_info` (full
traceback). It never receives connection kwargs.

### Rules

- `mark_connection_lost` logs once per loss (a state change), not once per
  failed query or timer tick.
- No kwargs, passwords, or key paths are logged. SSH tunnel error text and any
  other free text go through `redact` first.
- The SQL log is unchanged and still holds only statements.

## Testing

Existing style: fakes, no Textual app runs unless needed.

`tests/logging/test_app_log.py` (new): `setup_app_logging` against a temporary
config dir writes a record to `app.log`; `log_error` format, levels, redaction,
and traceback for `OTHER`; lifecycle calls emit lines; the crash hooks log a
traceback and chain to the previous hook; new settings default to INFO.

`tests/services/test_errors.py`:

- Every errno in the table classifies to its category with the expected hint.
- 1227 and 1142 hint parsing, including a non-matching message (empty hint,
  original message intact).
- sys vs performance_schema hint selection for 1049 and 1146.
- Driver and socket errors without errno (`BrokenPipeError`, "MySQL Connection
  not available.") classify as `CONNECTION_LOST`.
- Unknown exception, empty message, bytes message: `OTHER`, never raises.
- `message` equals the original text; the errno is not duplicated into it.
- `redact` for `password=`, `pwd=`, and URL user info; text without secrets is
  unchanged.

`tests/services/` updates: `metadata_locks`, `locks`, `users`, `transactions`
(statement history result), `performance` (GridData.error), `monitoring`
(Snapshot.error), `innodb_status` (reasons unchanged): failures now propagate or
carry a `DbError`, empty success stays empty.

`tests/ui/test_errors.py` and additions to `tests/ui/test_administration.py`:

- `error_markup` escapes brackets in messages (regression for the unescaped
  `[red]Error: {e}[/red]` sites) and omits missing parts.
- `reconnect_hint` per screen.
- `LiveTableView` failure handling with a stub fetch: CONNECTION_LOST keeps rows
  and stops live; ACCESS_DENIED clears the table and adds the placeholder; the
  placeholder row is not selectable as an item.
- Live timers skip fetching while `app.connection_lost`.
- `X` binding present on Administration and Monitoring and not conflicting with
  view bindings.
- `app.mark_connection_lost` / `apply_connection` flag lifecycle.

Manual checklist (needs a server): kill your own connection from another session
and watch each tab, the status bar, and `X`; a user without `PROCESS`; drop or
rename `sys` on a throwaway instance for the Metadata Locks and Performance tabs;
an Object Browser load as a user with restricted schemas; confirm hint text on
8.0, 8.4, and 9.x.

## Crash found during testing: concurrent use of the shared connection

Found 2026-11-29 in task 13 (user ran `DO SLEEP(60)` in the SQL Workspace,
killed it from MySQL Workbench; the app died with `Segmentation fault: 11`).
Present before this spec; the long statement only made it likely.

- **Root cause.** The SQL Workspace runs statements on a worker thread. Other
  code queries the same connection on the UI thread at the same time:
  Monitoring (live by default) and live Administration tabs keep their timers
  running after the user leaves their screen (Textual does not stop timers on
  installed, hidden screens; reproduced: 10 ticks/s while hidden), and Workspace
  autocomplete queries on the UI thread. The mysql-connector C extension crashes
  the process on concurrent use (reproduced against a local MySQL: exit 133/139
  with or without a KILL); the pure-Python driver corrupts the stream instead.
  This also broke the documented rule that sampling stops when the Monitoring
  screen is left (`docs/10-monitoring.md`).
- **Fix 1: one guard for the connection** (`connection/guard.py`).
  `ConnectionResult.connection` is a proxy that serializes every call, cursor
  call, and attribute read with one lock. Worker threads wait for it; the UI
  thread never waits and gets `ConnectionBusyError` instead (new category
  `busy`, label "Connection busy", logged at INFO). The Workspace holds the lock
  for a whole statement batch and for the whole streaming export.
  `ConnectionResult.close()` raises busy instead of closing under a running
  statement; reconnect and profile switching are refused while busy.
- **Fix 2: timers only poll a visible screen.** `_can_poll()` (screen on the
  stack with only modals above it, connection not lost, not busy) gates the
  Administration live views, Replication, InnoDB Status, and Monitoring timers.
- **Verified** against the user's local MySQL with the C extension: the same
  scenario through the guard gives "Connection busy" on the UI thread, a clean
  2013 on the worker, and exit 0.

## Risks

- **Driver behavior (partly verified 2026-11-29).** With the installed
  `mysql-connector-python` 9.7.0 (C extension) against a local MySQL, a killed
  running statement raises `OperationalError` errno 2013; later use raises
  `OperationalError("MySQL Connection not available.")` (errno -1) and `ping()`
  raises `InterfaceError`. All classify as connection lost. Other servers and
  the pure-Python driver path are not verified.
- **Behavior change in services.** Services that used to return `[]` now raise.
  All callers are views; each is covered in the task list. A missed caller would
  surface as a handled error line, not a crash, because the UI boundary catches.
- **Info-line height change** could affect layouts; checked by a headless
  mount of each Administration tab.
- **Many call sites** (about 40 touched). Tasks are grouped by surface to keep
  each reviewable.

## Documentation Updates (at close-out)

`docs/12-security.md` (Error Reporting: original message plus hint),
`docs/13-configuration.md` (`log_level` default INFO, what the app log records),
`docs/16-coding-standards.md` (Error Handling: classify at the boundary, specific
exceptions in services), `docs/07-administration.md` (unavailable vs empty,
reconnect key), `docs/04-navigation.md` (`X` on Administration and Monitoring),
`README.md` key table, `ROADMAP.md` (Milestone 8 error handling), `CHANGELOG.md`,
`docs/22-project-status.md`. No ADR: this is a convention, not an architecture
change. A decision-log entry (MDBA-0026) records "server messages are shown
unchanged; hints are additive".

## Decisions

| Decision | Reason |
|---|---|
| Scope: all surfaces in one spec (Q1) | The shared helper is the real work. |
| Lost connection: banner and stop live updates only, no reconnect prompt, no auto reconnect (Q2) | A new session loses session variables and open transactions. |
| Small built-in errno to hint table (Q3) | About 25 codes, parsed only where MySQL's text is stable. |
| Unavailable shown as a placeholder row in the table (Q4) | Visible where the data would be, impossible to confuse with empty. |
| Toast timeouts: 8 s, 12 s for connection errors (Q5) | One default instead of per-site values. |
| Log to the application log only (Q6) | The SQL log is for statements. |
| Statement history keeps its `list` return and raises on failure; modals catch and show `DbError` (no `StatementHistory` result type) | Same behavior for the user with less code; consistent with the other services. |
| `GridData.available` removed; `fetch_view`/`fetch_breakdown`/`fetch_statement_digest_sample` raise | A failed view is now an error the grid view shows through the shared placeholder row, instead of a second "unavailable" mechanism. |
| Replication `_rows_as_dicts` re-raises lost connections always, and access errors only for `SHOW REPLICA STATUS` (`required=True`) | Other reads are probes with fallbacks (`SHOW BINARY LOG STATUS` then `SHOW MASTER STATUS`) and must stay quiet; "no replication" must not hide "not allowed to look". |
| `fetch_innodb_status` now raises only on a lost connection | Everything else stays per-part, as built. |
| Errnos 2002 and 2003 show the label "Cannot connect" with a "check host, port, network" hint | There was no connection to lose at connect time. |
| SQL Workspace: user statement errors are not written to the application log (they are in the SQL log); lost connections and non-server exceptions are | A typo in a user's SQL is a result, not an application fault. |
| Browser: access and unavailable errors on index sizes and table grants are logged and shown in the Grants tab; other failures fail the metadata load | Matches "optional enrichment" without hiding a lost connection. |
| Fix the empty app log in this spec; default level becomes INFO for new settings files | Root cause is missing instrumentation, not a broken handler. INFO keeps lifecycle lines visible. |
| `utils/obfuscate.py` is not reused for log redaction | It is for stored passwords; a small pattern-based `redact` fits the need. This corrects the wording in requirements R7. |
| Services raise instead of returning empty on failure | Otherwise views cannot tell empty from unavailable. |
| Add `X` to Administration and Monitoring | The hint must name a key that works on the current screen. |
| Workspace appends a reconnect hint and updates the status bar on connection loss only (accepted 2026-11-29) | The server text stays unchanged. |

## Open Questions

None. To confirm during implementation against a real server: the exact driver
exceptions for a lost connection, and whether the `X` key is free in every
Administration and Monitoring view.
