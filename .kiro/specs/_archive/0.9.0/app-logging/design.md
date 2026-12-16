# App Logging Design

Status: Approved, 2026-12-06 (open questions answered: mixin on the main screens
plus the password prompt and export dialog; stall threshold 250 ms to start,
reviewed against real logs in tasks.md task 9)

Implements `requirements.md` in this folder. Facts about the current code were
read from the source (Textual 8.2.8) and not run.

## Overview

The work is one new module with small helpers, plus a handful of one-line hook
points in code that already exists. No new dependency, no new setting, no new
database access.

```
mydba_tui/logging/
    app_log.py      (changed)  setup, formatter, filters, start/stop lines
    timing.py       (new)      timed(), log_load(), thresholds
    watchdog.py     (new)      UI-thread stall detector (heartbeat + watchdog thread)
    nav.py          (new)      screen navigation tracking and the screen mixin
```

Hook points (each is small and listed under *Where it is called*):
`app.py`, `cli.py`, `ui/screens/administration.py` (`run_admin_load`, kill, live
keys), `ui/screens/main_workspace.py` (Object Browser loads), the other screens
(mixin), `ui/screens/workspace.py` (export), `services/monitoring_sampler.py`
(tick timing), `config/settings.py` (save).

## 1. Line format, run id, redaction (R1, R7)

Format changes from

```
%(asctime)s [%(levelname)s] %(name)s: %(message)s
```

to

```
%(asctime)s [%(levelname)s] %(run_id)s %(threadName)s %(name)s: %(message)s
```

Example:

```
2026-12-06 14:03:11 [INFO] a1b2c3 MainThread mydba.nav: Screen shown: name=workspace via=push elapsed_ms=84
2026-12-06 14:03:12 [DEBUG] a1b2c3 admin-load mydba.load: load ok source=administration.processlist role=monitoring rows=212 ms=41
```

- **Run id.** `RUN_ID = uuid4().hex[:6]`, created once when the module loads.
  A `RunIdFilter` is attached to the **handler** (not the logger), so records
  from every child logger (`mydba.app`, `mydba.errors`, `mydba.nav`, ...) get
  the `run_id` attribute. A filter on the logger would skip child loggers.
- **Redaction in one place.** `RedactingFormatter(logging.Formatter)` overrides
  `format()` and returns `redact(super().format(record))` using the existing
  `services.errors.redact`. Every line, including tracebacks, is redacted, so a
  new log call cannot forget it. `redact` only substitutes inside lines, so it
  keeps newlines in tracebacks (to be confirmed by a test).
- **No SQL, by construction.** None of the new helpers has a parameter for SQL
  text. Callers pass a source name, role, row count, and result. A test
  (R7) feeds SQL, a password, and a connection argument through every helper
  and asserts none is in the file.
- **Failure to write is not fatal.** `setup_app_logging` wraps handler creation
  in `try/except OSError`; on failure it prints one line to `sys.stderr` and
  installs a `NullHandler`. The handler's `handleError` is set to a no-op so a
  full disk later does not print tracebacks over the TUI.
- **No rotation.** Plain `FileHandler`, as today (decision 2026-12-06).

### Start and stop lines

`setup_app_logging` still only configures. A new `log_run_start(settings,
level_source)` writes the start block (one line per fact, `mydba.app`):

```
Run start: version=0.8.0 run=a1b2c3
Environment: python=3.12.x textual=8.2.8 mysql-connector=x.y.z os=Darwin-x.y arch=arm64
Settings: path=... theme=... log_level=INFO (source=cli|settings) sql_log=true refresh_interval=5 export_format=csv
```

Versions come from `importlib.metadata.version(...)` (each in `try/except
PackageNotFoundError`, shown as `?`). The terminal size is logged from
`App.on_mount` (`Terminal: columns=.. rows=..`) because it is unknown earlier.
Settings contain no secrets (theme, intervals, formats), so values are logged.

The stop line, `Run stop: run=a1b2c3 duration_s=...`, is written from the App's
shutdown path. Textual calls `App._on_exit_app` (private) and `on_unmount`
(public); the design uses `on_unmount` plus an `atexit` fallback guarded by a
module flag so it is written once. Implementation verifies which fires on `F10` (the
exit key) and a crash.

## 2. `--log-level` (R6)

`cli.py`:

- New `CliOptions.log_level: str = ""`.
- New option in the `mydba options` group:
  `--log-level {DEBUG,INFO,WARNING,ERROR}` (`type=str.upper`, so `debug` works).
- `MyDBAApp._setup_logging` uses `cli_options.log_level or settings.log_level`.
  The value is never written back to `settings.yaml`. The start block records
  `source=cli` or `source=settings`.

## 3. Timing helpers (R3, R5)

`logging/timing.py`:

```python
SLOW_LOAD_MS = 500      # constants; become settings in 0.11.0
STALL_MS = 250

@contextmanager
def timed(source: str, role: str = "") -> Iterator[LoadTimer]: ...

class LoadTimer:
    rows: int | None
    result: str          # "ok" (default), "empty", "unavailable", "error"

def log_load(source, role, ms, result="ok", rows=None) -> None: ...
```

Behavior of `timed`:

1. On enter: `DEBUG` line `load start source=... role=...`.
2. On exit: measure with `time.perf_counter()`.
   - `DEBUG`: `load <result> source=... role=... rows=... ms=...`.
   - `INFO` instead when `ms >= SLOW_LOAD_MS` or `result != "ok"/"empty"`:
     the same text, at the higher level, so slow and failed loads show at the
     default level and normal loads only at `DEBUG` (R3).
3. On an exception: result `error`, the exception is re-raised unchanged
   (error text is logged by the existing `log_error`, not duplicated here).

The logger is `mydba.load`. The `source` string is the one already passed to
`log_sql` (for example `administration.processlist`, `browser.tables`), so
`app.log` and `sql.log` can be matched by source and time (R3, third bullet).

`timed` is cheap at `INFO`: it takes two `perf_counter()` calls and one
`isEnabledFor(DEBUG)` check before building any string.

### Where it is called

| Hook | Place | Notes |
|---|---|---|
| Administration loads | `run_admin_load` in `ui/screens/administration.py`, around `fetch()` (both the worker path and the inline path) | Source is derived from the view's name; role is `view._load_role`. Row count taken from `len(result)` when the result is sized, else `None` |
| Object Browser loads | `_load_schemas`, `_load_object_types`, `_load_objects`, `_load_optional`, `_load_ddl` in `ui/screens/main_workspace.py` | These run on the UI thread today; the timing makes that visible |
| Monitoring tick | `MonitoringSampler` tick in `services/monitoring_sampler.py` | `DEBUG` per tick; `INFO` only when slow or failed. Thread name is `mydba-monitoring` already |
| Kill, cancel | `services/processlist.kill_session` caller, workspace cancel | `INFO`: `Kill: session=<id> query_only=<bool> result=ok|error`. Never the statement |
| Export | `_do_export_to_file` in `ui/screens/workspace.py` and the Object Browser/Administration export paths that call `export_result_set` | `INFO`: `Export: format=csv rows=N ms=.. path=... result=ok|error`. Path is a file path chosen by the user, not data |
| Live updates | `action_toggle_live`, `action_cycle_interval` in the Administration views and Monitoring | `INFO`: `Live: view=<name> state=on|off`, `Interval: seconds=N` |
| Settings | `save_settings` in `config/settings.py` | `INFO`: `Settings saved: path=... changed=theme,refresh_interval` (key names; values too, since settings hold no secrets). Compares with the last loaded or saved values kept in a module variable |
| Theme | `watch_theme` in `app.py` | One `INFO` line (`Theme changed: from=.. to=..`) |

A single `log_load` call is also used by code paths where a context manager is
awkward.

## 4. Navigation and screen timing (R2)

`logging/nav.py` has two parts.

**Request side (App overrides).** `MyDBAApp` overrides `push_screen`,
`pop_screen`, and `switch_screen`. Each records a pending navigation
`(kind, target, perf_counter())` in `self._nav` and then calls `super()`
unchanged (same arguments, same return value). The override adds no `await`
and changes no behavior. Only the most recent request is kept; if one is
already pending it is logged as `Navigation superseded`.

**Result side (screen mixin).** Textual's `ScreenResume` and `ScreenSuspend`
events do not bubble, so the App cannot see them. A small `LoggedScreen`
mixin, added to the mydba screen classes, defines:

- `on_screen_suspend`: `INFO` `Screen left: name=<screen>`.
- `on_screen_resume`: if a navigation is pending, schedule
  `call_after_refresh` and then log `INFO` `Screen shown: name=<screen>
  via=push|pop|switch elapsed_ms=N`. `call_after_refresh` runs after the first
  paint, so the time includes mount and render.
- `on_unmount`: `DEBUG` `Screen unmounted: name=<screen>`.

`elapsed_ms` runs from the override (the request) to the first paint of the
target, so leaving the SQL Workspace shows as one number with the target's name.
The stall detector (next section) explains *why* when it is large.

Tab switches in Administration, Monitoring, and the Object Browser log
`DEBUG` `Tab shown: screen=.. tab=.. elapsed_ms=..` from their existing tab
change handlers.

The mixin is applied to: `MainWorkspaceScreen`, `WorkspaceScreen`,
`AdministrationScreen`, `MonitoringScreen`, `BrowserScreen`, `ProfilesScreen`,
`SettingsScreen`, and the modal prompts that matter for flow (password prompt,
export dialogs) where cheap. Screen "name" is the class name without
`Screen`.

## 5. UI-thread stall detector (R4)

`logging/watchdog.py` has one class, `StallWatchdog`, started from
`App.on_mount` and stopped on exit.

Two cooperating parts:

1. **Heartbeat on the UI thread.** `App.set_interval(0.1, beat)`. `beat` only
   stores `time.perf_counter()` into a plain attribute (a float assignment is
   atomic in CPython). It also stores a short label of the last known action:
   the current screen name and the last navigation, read from `self._nav`.
2. **Watchdog thread** (`mydba-watchdog`, daemon). Every 50 ms it compares
   `perf_counter()` with the last heartbeat. When the gap exceeds `STALL_MS`
   (250 ms) and no stall is already open, it logs a `WARNING`:

   ```
   UI stall started: gap_ms=312 last_screen=workspace last_nav=pop->main
   ```

   and, at `DEBUG`, the main thread's current Python stack taken with
   `sys._current_frames()[main_thread_id]` formatted by `traceback.format_stack`.
   When the heartbeat resumes it logs `UI stall ended: total_ms=...`. If the stall
   keeps going, the stack is logged again every 500 ms so a long block shows
   where it was spending the time.

Why a thread and a heartbeat, not only a timer: a timer on the event loop can
only report a stall after it ends, and cannot say what the UI thread was doing.
The watchdog thread reads the UI thread's stack from outside, which is what
`workspace-exit-speed` needs.

Safety against the rules in R4 and the shared-connection memory:

- The thread reads two floats and the main thread's frame. It never touches a
  `Connection`, a cursor, `ConnectionGuard`, or any widget.
- It starts after logging is configured and exits with the app (`daemon=True`,
  plus a stop event set at shutdown).
- Cost: one 0.1 s timer and one thread sleeping 50 ms. The stack is formatted
  only when a stall is detected and only if `DEBUG` is on.
- The "stack at WARNING" question: the stall line is `WARNING` (always visible),
  the stack is `DEBUG` (needs `--log-level DEBUG`). That keeps normal logs short
  while a single `--log-level DEBUG` run gives the full evidence.

The detector is active at every level except when `log_level` is `ERROR` (a
`WARNING` line would be filtered anyway); then it is not started.

## 6. Levels (R6)

| Level | Records |
|---|---|
| `ERROR` | Unclassified errors with traceback, crashes |
| `WARNING` | Handled errors (existing), UI stalls, tool limits not applied |
| `INFO` (default) | Run start/stop, environment, connect/disconnect/reconnect (existing), screen shown/left with timing, slow or failed loads, kill/cancel, export, settings save, theme, live on/off and interval |
| `DEBUG` | Every load start and finish, tab switches, worker start/finish, screen unmount, Monitoring ticks, stall stacks |

Worker start and finish (`DEBUG`) are logged in `run_admin_load`'s `work`
function and in the existing `@work` functions in `app.py` and `profiles.py`, with
the worker name and duration, using the same `timed` helper.

## 7. Documentation

Same list as R8: `docs/12-security.md`, `docs/13-configuration.md` (levels table,
`--log-level`), `docs/16-coding-standards.md` (how to log: `timed`, no SQL in
`app.log`), `docs/04-navigation.md` is not touched (no key changes), the
`settings.yaml` comment block in `config/settings.py`, `README.md` (command-line
options), `CHANGELOG.md`, `docs/21-project-status.md`, `ROADMAP.md`.

## 8. Tests

In the existing style (`pytest`, no real server):

- **Format and run id:** a record from a child logger carries the run id and the
  thread name; `RunIdFilter` on the handler covers child loggers.
- **Redaction:** `password=secret` and `mysql://u:p@host/` in a message and in a
  traceback are masked in the file; newlines are kept.
- **No SQL:** all new helpers called with SQL-like and password-like values in
  their text arguments; file content checked.
- **`timed`:** `DEBUG` only for a fast `ok` load; `INFO` when slow (clock
  patched) or on `error`; the exception is re-raised.
- **Start and stop lines:** written once, with the environment fields; stop
  written once on repeated shutdown.
- **`--log-level`:** parsed, upper-cased, overrides the setting, not saved.
- **Watchdog:** with a patched clock, a missed heartbeat produces one
  `stall started` and one `stall ended`; the thread stops on `stop()`; it never
  imports or touches connection code (a test asserts the module's imports).
- **Navigation:** pending navigation recorded by the overrides, cleared by the
  mixin, with `elapsed_ms` present (Textual `run_test` pilot).
- **Write failure:** an unwritable log directory does not raise, and prints one
  line to `stderr`.

## Decisions

1. **One redacting formatter instead of redacting at each call.** Safer by
   construction.
2. **Run id and thread name in every line**, applied through a handler filter
   so child loggers are covered.
3. **A watchdog thread in addition to a heartbeat**, to capture the UI thread's
   stack during a stall. This refines R4 ("one lightweight timer") to "one
   timer and one sleeping thread"; the requirement text is updated to match.
4. **Navigation timing through App overrides plus a screen mixin**, because
   Textual's screen events do not bubble to the App.
5. **Stall line at `WARNING`, stacks at `DEBUG`.**
6. **No rotation, no new settings.** Thresholds are constants in `timing.py`.
7. **Stop line uses `on_unmount` with an `atexit` fallback**; the exact hook is
   confirmed during implementation.

## Open Questions

1. **Mixin on which screens?** The list in section 4 covers every main screen.
   Add the small modal dialogs too, or only the main screens? Proposed: main
   screens plus the password prompt and the export dialog.
2. **Stall threshold 250 ms** is a guess. Textual's own redraw can take more on
   a very large grid. Proposed: ship 250 ms, look at the first real logs, and
   adjust the constant before the release.
