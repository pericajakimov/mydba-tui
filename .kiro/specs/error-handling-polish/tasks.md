# Error Handling Polish Tasks

Status: Done, 2026-11-29 (567 tests; `make format lint typecheck test` pass).

Spec: `requirements.md` (R1 to R9 are its stories 1 to 9), `design.md`.

Execution plan: Kiro implements tasks 1 to 12 in one run, ticking each box as it
finishes, then runs `make format lint typecheck test`. You then run `make all`
and try the manual checklist (task 13, with Kiro recording findings). After you
confirm, Kiro does task 14 (docs) and proposes one commit message. This spec
touches about 40 call sites; if a task turns out much larger than expected, Kiro
stops at that task boundary and reports instead of pushing on.

Use the Makefile for everything: `make lint`, `make typecheck`, `make test`,
`make all`.

Server targets are MDBA-0024: MySQL 8.0, 8.4, 9.7+ with Percona and Aurora
first-class. Do not add MySQL 5.7 or MariaDB specific code.

- [x] 1. Error classifier (R1, R7)
  - Create `services/errors.py`: `ErrorCategory`, `DbError`, `classify()`,
    errno/hint table, hint parsers for 1227, 1142/1143/1370, sys vs
    performance_schema hints for 1049/1146/1109, `redact()`.
  - Done when: `classify` never raises (empty/bytes messages, non-DB
    exceptions), the original message is preserved unchanged, errno is not
    duplicated into the message.
  - Test: `tests/services/test_errors.py` per the design (every table errno,
    parsers with non-matching messages, driver/socket errors without errno,
    redaction).

- [x] 2. Application log fix and `log_error` (R7)
  - Add `log_error` to `logging/app_log.py` (WARNING for known categories,
    ERROR with traceback for OTHER, redacted, one line, max 500 chars).
  - Add lifecycle INFO lines in `app.py`: start, connect (profile, vendor,
    version, no credentials), disconnect, reconnect start/finish.
  - Install `sys.excepthook` and `threading.excepthook` in `main()` logging to
    `mydba.crash` and chaining to the previous hooks.
  - Change `DEFAULT_LOG_LEVEL` to `INFO`; update the settings comment text.
  - Done when: starting and connecting writes lines to `app.log` with the
    default settings; an uncaught exception in a worker thread writes a
    traceback.
  - Test: `tests/logging/test_app_log.py` (temporary config dir; record reaches
    the file; `log_error` formats and levels; hooks log and chain; default
    level). This is the regression guard for the empty-log problem.

- [x] 3. UI error helpers (R1, R6)
  - Create `ui/errors.py`: `error_markup`, `notify_error`, `notify_failure`,
    `reconnect_hint`, `ERROR_TIMEOUT = 8`, `CONNECTION_ERROR_TIMEOUT = 12`,
    `report_view_error` (classify, log, lost-connection handling hook).
  - Done when: markup escapes server text, omits missing parts, labels match
    the design, `notify_failure` accepts non-DB exceptions.
  - Test: `tests/ui/test_errors.py` including a bracket-containing message
    regression and `reconnect_hint` per screen.

- [x] 4. Connection-lost state, `X` binding, reload after reconnect (R2)
  - `MydbaApp`: `connection_lost`, `mark_connection_lost(err)` (logs once, sets
    the status bar text, updates mounted `StatusBar` widgets), reset in
    `apply_connection`.
  - Add `Binding("x", "reconnect", ...)` to `AdministrationScreen` and
    `MonitoringScreen`; add `reload_after_reconnect()` to both (Administration
    refreshes the active tab's views, Monitoring calls `_sample_all()`).
  - Confirm `X` conflicts with no view binding (test).
  - Done when: after a reconnect from Administration or Monitoring the visible
    views reload and the lost marker clears.
  - Test: flag lifecycle, bindings present, no key conflicts.

- [x] 5. `LiveTableView` failure handling (R2, R4, R6)
  - `action_refresh` routes errors through `report_view_error`; behavior by
    category per the design table; placeholder row with the `__unavailable__`
    key that is never selectable; `.live-info` height becomes
    `auto` with a max of 4; `_stop_live()`; timers return early while
    `app.connection_lost`.
  - Done when: connection lost keeps rows and stops live; access/unavailable
    clears the table and shows the placeholder; Enter/k/W do nothing on it.
  - Test: stub-fetch tests for each category and for the timer guard.

- [x] 6. Services stop swallowing: locks, metadata locks, users (R4, R8)
  - Remove the broad catches in `locks`, `metadata_locks`, `users` (including
    the grants lookup); narrow to `mysql.connector.errors.Error` where a catch
    remains. The grants modal shows `error_markup` on failure.
  - Done when: a failing query raises; an empty success still returns `[]`;
    Locks, Metadata Locks, and Users tabs show the placeholder when the sys
    schema or privileges are missing.
  - Test: update `tests/services/test_locks.py`, `test_metadata_locks.py`,
    `test_users.py` (failure now propagates, empty stays empty).

- [x] 7. Performance grids and statement history (R4)
  - `GridData` gains `error: DbError | None`; `PerfGridView` shows
    `error_markup` instead of the generic note.
  - `fetch_statement_history` returns `StatementHistory(entries, error)`;
    `_render_statement_history` and its three detail modals show the error, and
    keep the existing text for an empty success.
  - Done when: denied access to performance_schema shows the real reason; an
    empty history still reads as before.
  - Test: update `tests/services/test_performance.py`, `test_transactions.py`.

- [x] 8. Replication, InnoDB Status, Monitoring (R2, R4)
  - Route `ReplicationView`, `InnoDbStatusView`, and the Monitoring sub-views
    through `report_view_error`; add `_stop_live()` to each; skip timer fetches
    while `app.connection_lost`.
  - `Snapshot` gains `error: DbError | None`; optional metric reads keep their
    -1 or `{}` degradation only for access/unavailable errors and re-raise on
    connection loss.
  - `services/innodb_status._reason` builds from `classify` and keeps its
    current strings.
  - Done when: a lost connection stops live updates on these views and shows the
    shared message; existing InnoDB Status tests still pass unchanged.
  - Test: update `tests/services/test_monitoring.py`; reason-string regression in
    `test_innodb_status.py`.

- [x] 9. Object Browser, dependencies, browser extras (R5, R8)
  - Replace the generic "Failed to load ..." notifications and the sample-data
    and dependency-graph error text in `main_workspace.py` with
    `notify_failure` / `error_markup`.
  - `services/dependencies` enumerations propagate errors instead of returning
    `[]`.
  - `fetch_index_sizes` and `fetch_table_grants` catch only
    `mysql.connector.errors.Error`; access-denied returns an explicit
    unavailable result shown in its panel; other categories propagate.
  - Done when: a restricted user sees the reason in the browser instead of a
    generic message or a silently empty panel.
  - Test: update `tests/services/test_browser.py`, `test_dependencies.py`.

- [x] 10. Action failures and connection screens (R6)
  - Convert the four `Kill failed:` sites and the workspace save, load, export,
    format, and save-log failures to `notify_failure`.
  - `app.py` `Connection failed` / `Reconnect failed` and `profiles.py` use
    `error_markup` for the body (the credentials-prompt path for errnos 1044,
    1045, 1698 is unchanged).
  - Done when: all toasts follow one pattern and timeouts.
  - Test: spot tests for the helper integration where a Textual run is not
    needed; manual check in task 13.

- [x] 11. SQL Workspace connection-lost addition (R2)
  - In `workspace.py` `_append_error`'s caller path: classify the exception; on
    `CONNECTION_LOST` mark the app (via `call_from_thread`) and append one dim
    "Press Ctrl+Shift+X to reconnect." line below the unchanged server message.
  - Done when: a lost connection during a query updates the status bar and shows
    the hint; all other errors render exactly as before.
  - Test: `_append_error`/hint helper unit test; manual check in task 13.

- [x] 12. Narrow exceptions on touched paths (R8)
  - Sweep the files changed in tasks 5 to 11: `except Exception` in services
    becomes `except mysql.connector.errors.Error`; the single remaining
    UI-boundary catch per view goes through `report_view_error`. Leave the
    decode helpers (`_str`) and untouched modules as they are.
  - Done when: `grep "except Exception"` over the touched services shows only
    the intentional boundary and decode cases.
  - Test: the full suite passes.

- [x] 12a. Fix crash on concurrent use of the shared connection (found in task 13)
  - Root cause and fix recorded in `design.md` ("Crash found during testing").
  - `connection/guard.py`: one lock for the shared connection; worker threads
    wait, the UI thread gets "Connection busy". The SQL Workspace holds it per
    batch and per streaming export. Reconnect and profile switching refuse while
    busy.
  - `_can_poll()` gates every live timer: visible screen only, not lost, not busy.
  - Tests: `tests/connection/test_guard.py`, `tests/ui/test_polling.py`.
  - Verified against the local MySQL (C extension): no crash, exit 0.

- [x] 13. Real-server verification (R2, R3, R4)
  - Result (2026-11-29): user tested against a local MySQL. The first run found
    the concurrent-connection segfault (fixed in 12a); after the fix the user
    confirmed the checklist works. Driver findings are recorded under Risks in
    `design.md`. Not separately verified: Percona, Aurora, and 9.x.
  - You run `make all` and work through the manual checklist from the design:
    kill your own connection from another session and watch each tab, the
    status bar, and `X`; a user without `PROCESS`; `sys` missing on a throwaway
    instance; a restricted Object Browser user; hint text on 8.0, 8.4, and 9.x.
  - Confirm the real exceptions and errnos raised by the installed
    `mysql-connector-python` for a killed or closed connection, and adjust the
    classifier table where they differ.
  - Check that `~/.config/mydba/logs/app.log` now contains start, connect,
    handled-error, and connection-lost lines.
  - Record findings in `design.md` under Decisions.
  - Done when: each item is checked or marked "not verified" in the spec.

- [x] 14. Documentation close-out (R9)
  - Update `docs/12-security.md`, `docs/13-configuration.md`,
    `docs/16-coding-standards.md`, `docs/07-administration.md`,
    `docs/04-navigation.md` (`X` on Administration and Monitoring), `README.md`
    key table, `ROADMAP.md`, `CHANGELOG.md`, `docs/21-project-status.md`; add
    MDBA-0026 to `docs/17-decision-log.md`.
  - Mark this file `Status: Done, <date>`.
  - Run `make format lint typecheck test`.
  - Done when: docs match behavior and all gates pass. Kiro then proposes one
    commit message.
