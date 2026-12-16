# App Logging Tasks

Status: Done, 2026-12-06

Spec: `requirements.md` (R1 to R8 are its stories 1 to 8), `design.md`.

Execution plan: Kiro implements tasks 1 to 8 in one run, ticking each box as it
finishes, then runs `make format lint typecheck test` (everything in `make all`
except `run`, which is interactive). You then run `make all` once and try the app
(task 9 is your real-server check, with Kiro recording the findings in this
file). After you confirm, Kiro does task 10 (docs) and proposes one commit
message. If task 4 or 6 turns out larger than expected, Kiro stops at that
boundary and reports instead of pushing on.

Use the Makefile for everything: `make lint`, `make typecheck`, `make test`,
`make all`. Do not call the venv tools directly.

Rules for every task (from the project memory and `design.md`):

- Logging code never touches a MySQL connection or a widget from another thread.
- No SQL text, row data, or password reaches `app.log`; the new helpers have no
  parameter for SQL.
- No new timer or thread may use the shared connection (see the connection
  threading rules).
- Existing log wording (connect, reconnect, errors, crashes) stays as it is.

- [x] 1. Log core: format, run id, redaction, safe setup (R1, R7)
  - In `logging/app_log.py`: add `RUN_ID`, `RunIdFilter` (attached to the
    handler), and `RedactingFormatter` (wraps `services.errors.redact`). Change
    the format to include run id and thread name (design section 1).
  - Make `setup_app_logging` safe: on `OSError` print one line to `stderr`,
    install a `NullHandler`, and set the handler's `handleError` to a no-op.
  - Add `log_run_start(...)` (start block: version, run id, Python, Textual,
    mysql-connector, OS, settings and the log-level source) and
    `log_run_stop()` (duration, written once). Versions through
    `importlib.metadata` with a `?` fallback.
  - Done when: every line has run id and thread; `ruff` and `mypy` pass.
  - Test: `tests/logging/test_app_log.py`. Child logger gets run id and thread
    name; `password=...` and `scheme://user:pw@host` masked in messages and in a
    traceback (newlines kept); an unwritable directory does not raise and writes
    one line to `stderr`; stop line is written once on repeated calls.

- [x] 2. `--log-level` and app wiring (R1, R6)
  - `cli.py`: `CliOptions.log_level`, option `--log-level
    {DEBUG,INFO,WARNING,ERROR}` (case-insensitive), in the `mydba options`
    group.
  - `app.py`: `_setup_logging` uses `cli_options.log_level or
    settings.log_level` and records the source; write the start block; log the
    terminal size from `on_mount`; write the stop line from `on_unmount` with an
    `atexit` fallback guarded by a flag. Confirm which hook fires on `F10`
    (the exit key) and an exception, and record it in a code comment.
  - Done when: `mydba --log-level debug` starts at `DEBUG`; the setting file is
    unchanged; the stop line appears after a normal exit.
  - Test: `tests/test_cli.py` (parsing, upper-casing, invalid value rejected),
    and a test that the override is not saved by `save_settings`.

- [x] 3. Timing helpers (R3, R5, R6)
  - Add `logging/timing.py`: `SLOW_LOAD_MS = 500`, `STALL_MS = 250`, `timed()`
    context manager, `LoadTimer` (`rows`, `result`), `log_load()`. Level rules:
    `DEBUG` for fast `ok` or `empty`; `INFO` when slow or `unavailable` or
    `error`. Exceptions are re-raised unchanged. Logger name `mydba.load`.
  - Done when: a fast `ok` load writes nothing at `INFO`; building the message is
    skipped when `DEBUG` is off for the fast path.
  - Test: `tests/logging/test_timing.py` with a patched clock: fast ok is
    `DEBUG` only, slow is `INFO`, error is `INFO` and re-raises, no SQL-like
    argument can be passed (signature check), rows and role appear.

- [x] 4. Hook the loads (R3, R5)
  - `ui/screens/administration.py` `run_admin_load`: wrap `fetch()` in `timed`
    on both the worker path and the inline path; source from the view name,
    role from `view._load_role`, rows from `len(result)` when sized. Log worker
    start and finish at `DEBUG`.
  - `ui/screens/main_workspace.py`: wrap `_load_schemas`, `_load_object_types`,
    `_load_objects`, `_load_optional`, and `_load_ddl` (UI-thread loads).
  - `services/monitoring_sampler.py`: `DEBUG` per tick, `INFO` when slow or
    failed (no change to sampling or locking).
  - Worker lifecycle (`DEBUG`) for the `@work` functions in `app.py` and
    `ui/screens/profiles.py`.
  - Use the same `source` strings as the existing `log_sql(..., source)` calls.
  - Done when: opening a tab at `DEBUG` shows one start and one finish line with
    role and thread; at `INFO` only slow or failed loads appear.
  - Test: `run_admin_load` with a fake view and fake fetch (ok, empty, raises)
    produces the expected lines; Monitoring tick timing with a fake sampler.

- [x] 5. Action lines (R5)
  - `INFO` lines for: kill (session id, `query_only`, result; never the
    statement), cancel (existing line kept), export (format, rows, ms, path,
    result) in `_do_export_to_file` and the other `export_result_set` callers,
    live on/off and interval change (Administration views and Monitoring),
    settings save with changed keys (compare with the last loaded or saved
    values in `config/settings.py`), and theme change in `watch_theme`.
  - Done when: each action above writes exactly one line with the fields from
    `design.md` section 3.
  - Test: settings-diff helper (changed keys only, no change means no line),
    kill and export helpers with fakes; assert no SQL in the written text.

- [x] 6. Navigation and screen timing (R2)
  - Add `logging/nav.py`: pending-navigation record, `LoggedScreen` mixin
    (`on_screen_suspend`, `on_screen_resume`, `on_unmount`), screen display name.
  - `app.py`: override `push_screen`, `pop_screen`, `switch_screen` to record
    the request and call `super()` unchanged (same arguments and return).
  - Apply the mixin to `MainWorkspaceScreen`, `WorkspaceScreen`,
    `AdministrationScreen`, `MonitoringScreen`, `BrowserScreen`,
    `ProfilesScreen`, `SettingsScreen`, the password prompt, and the export
    dialog. Check that the mixin does not shadow existing `on_*` handlers
    (merge into them where a screen already defines one).
  - Tab switches in Administration, Monitoring, and the Object Browser: `DEBUG`
    `Tab shown` lines from the existing tab-change handlers.
  - Done when: leaving the SQL Workspace writes `Screen left`, then
    `Screen shown ... elapsed_ms=N`; behavior of every screen is unchanged.
  - Test: Textual `run_test` pilot: push, pop, and switch each produce one
    shown line with `elapsed_ms`; a superseded navigation is logged; overrides
    return what `super()` returns.

- [x] 7. UI-thread stall watchdog (R4)
  - Add `logging/watchdog.py` with `StallWatchdog`: 0.1 s heartbeat via
    `App.set_interval` storing a timestamp and a last-action label; daemon
    thread `mydba-watchdog` checking every 50 ms; `WARNING` on stall start and
    end; stack of the main thread at `DEBUG`, repeated every 500 ms while the
    stall lasts. Start from `App.on_mount`, stop on exit. Not started when the
    level is `ERROR`.
  - The module must import nothing from `connection`, `services`, or `ui`.
  - Done when: a sleep of 0.5 s on the UI thread produces one start and one end
    line, and no line when the UI thread is responsive.
  - Test: patched clock and a fake heartbeat: one start and one end line per
    stall, thread stops on `stop()`, the module's imports contain no database or
    widget code (assert on `sys.modules` delta or the source imports).

- [x] 8. Close the loop in code (R6, R7)
  - Update the `log_level` comment block written to `settings.yaml` (what each
    level records) and the `Settings` docstring.
  - Add the cross-helper safety test: SQL text, a password, and a connection
    keyword argument passed through every new helper never appear in the file.
  - Run `make format lint typecheck test` and fix everything.
  - Done when: all four pass.

- [x] 9. Real-app check (you, with Kiro recording findings)
  - Run `make all`, then separately `mydba --log-level debug`. Open Browser,
    Administration (a few tabs), Monitoring, the SQL Workspace; run a statement;
    go out of the Workspace; quit with `F10`.
  - Check `~/.config/mydba/logs/app.log`: start block, screen lines with
    `elapsed_ms`, slow or failed loads at `INFO`, stall lines (and stacks at
    `DEBUG`), stop line, no SQL or password anywhere.
  - Record the numbers for leaving the SQL Workspace and any stall stacks in
    "Findings" at the end of this file. They are the input for
    `workspace-exit-speed`.
  - Decide whether 250 ms is the right stall threshold (design open question 2).

- [x] 10. Documentation close-out (R8)
  - Update `docs/12-security.md` (Application Logging: new entries, no SQL, no
    data), `docs/13-configuration.md` (Logging Configuration: levels table,
    `--log-level`, no rotation yet), `docs/16-coding-standards.md` (Logging:
    use `timed`, never SQL in `app.log`), `README.md` (command-line option),
    `CHANGELOG.md` (`[Unreleased]` > Added), `ROADMAP.md`,
    `docs/21-project-status.md` (spec to Completed, Active Spec to the next one),
    and add a decision-log entry in `docs/17-decision-log.md` (MDBA-0028:
    stall watchdog and redacting formatter).
  - Mark this file `Status: Done, <date>`.
  - Propose one commit message. You commit.

## Findings

Run 898b6e, 2026-12-06, `--log-level debug`, local MySQL 8.4.10, 330 s, terminal 245x66.

- **Log content is as designed.** Start block, `Screen left/shown` with `elapsed_ms`,
  `Tab shown`, one start and one finish line per load (role and thread correct),
  Monitoring ticks every 5 s (36 to 79 ms), worker lines, stack at `DEBUG`, and a
  `Run stop` line with the duration. No SQL, password, or row data in the file.
- **Leaving a screen back to the Object Browser (`main_workspace via=pop`)** is slow
  every time, and each one produces a UI stall:

  | From | `elapsed_ms` | Stall (`total_ms`) |
  |---|---|---|
  | profiles (after connect) | 321 | 415 |
  | workspace (SQL Workspace) | 369 | 462 |
  | administration | 388 | 482 |
  | monitoring | 353 | 363 |

  Going the other way is fast: workspace push 32 to 134 ms, monitoring 200 ms,
  administration 247 ms.
- **Cause (from the stall stack, not a guess):** `MainWorkspaceScreen.on_screen_resume`
  calls `_build_dependency_graph()` on the UI thread. It runs
  `build_dependency_graph(conn_result.connection)` and parses every object definition
  (`services/dependencies.py`, `_parse_references`) each time the screen is shown. It also
  runs one `browser.schemas` load (5 to 7 ms), which is not the problem.
  Slowness is not specific to the SQL Workspace: any return to the Object Browser pays it.
  This is the input for `workspace-exit-speed`.
- **Gap in the logs:** `_build_dependency_graph` is not wrapped in `timed`, so only the stall
  shows it. `workspace-exit-speed` should add a `browser.dependency_graph` timing.
- **Stall threshold:** 250 ms is right. Real stalls were 363 to 482 ms, and no stall line
  appeared during normal use (Administration tabs, 5 s Monitoring ticks). The watchdog
  reports the start at 270 to 307 ms gap, as expected.
