# Connection Model Design

Implements `requirements.md` in this folder (stories 1 to 12, answers to Q1 to
Q15). Status: review points R1 to R4 answered 2026-12-06 and applied (cancel key
is `F9` only; the Monitoring connection also serves Administration live
refresh). `tasks.md` follows in this folder.

## Overview

One server per process, three connections to it, each with its own job:

```
                         +-----------------------------+
                         |  ConnectionSet (one profile)|
                         |  one SSH tunnel (optional)  |
                         |  one PasswordVault          |
                         +-----------------------------+
                           |            |             |
    mydba [sql workspace]  mydba [tui]  mydba [monitoring]
              (user's session)     (UI thread)   (background work)
                    |                  |               |
        Workspace worker thread   browser, details, MonitoringSampler thread
        (execute, explain,        autocomplete,     + Administration data-load
         direct export)           detect, KILL      workers (guard-serialized)
```

Each connection keeps its own `ConnectionGuard`. The Workspace and UI
connections have one user thread each, so their guards never conflict. The
Monitoring connection is the **background connection**: the sampler thread and
the short-lived Administration data-load workers share it, and the guard
serializes them (worker threads wait, the UI thread never touches it). The
guards also stay as the safety net for single-connection mode and for mistakes.

The design keeps the diff small by one rule: `app.db_connection` keeps its
meaning "the connection the UI thread uses" (the UI role). About 50 existing
call sites in the browser, Administration, and `main_workspace.py` need no
change. Only the SQL Workspace (5 sites) and Monitoring (3 sites) move to their
own roles, and the Administration data loading moves to the Monitoring role
(see "Administration data loads on the Monitoring connection"). In single-connection mode `db_connection`
simply points at the SQL
Workspace connection, which is how fallback works with no special cases in the
callers.

## Architecture Fit

New and changed modules (names are proposals):

- **`connection/roles.py`** (new, no Textual imports): `ConnectionRole`
  (`WORKSPACE`, `UI`, `MONITORING`), their `program_name`, SQL log source
  prefixes, and the fixed tool limits.
- **`connection/connector.py`** (changed): `connect()` gets a `role` and an
  optional shared tunnel port; applies the init command and the role limits.
  `ConnectionResult` gains `role` and `session_id`.
- **`connection/vault.py`** (new): `PasswordVault`, the in-memory obfuscated
  password (story 9).
- **`connection/connection_set.py`** (new): `ConnectionSet` owns the three
  `ConnectionResult`s, the tunnel, the mode, and the vault. Pure Python, no UI.
- **`connection/supervisor.py`** (new): `ReconnectSupervisor`, the background
  retry loop for the UI and Monitoring connections (story 7).
- **`services/monitoring_sampler.py`** (new): `MonitoringSampler` and
  `MonitoringHistory` (story 4). `services/monitoring.py` (`fetch_snapshot`,
  `fetch_replication`) is unchanged.
- **`services/sessions.py`** (new): `SessionRegistry` mapping session IDs to
  roles, used for marking and kill rules.
- **`app.py`** (changed): holds the `ConnectionSet`, exposes accessors, applies
  state changes on the UI thread.
- **Screens**: `workspace.py`, `monitoring.py`, `administration.py` (marking,
  kill rules, data loads on workers), `profiles.py` (status bar) change as
  described below.

No new dependencies. `secrets` and `os` from the standard library provide the
random key.

## Roles and fixed limits (`connection/roles.py`)

```python
class ConnectionRole(StrEnum):
    WORKSPACE = "workspace"
    UI = "ui"
    MONITORING = "monitoring"

PROGRAM_NAME = {
    ConnectionRole.WORKSPACE: "mydba [sql workspace]",
    ConnectionRole.UI: "mydba [tui]",
    ConnectionRole.MONITORING: "mydba [monitoring]",
}

# Applied on UI and Monitoring only, after the init command, so they always win.
TOOL_LIMITS = (
    ("lock_wait_timeout", 5),
    ("innodb_lock_wait_timeout", 5),
    ("max_execution_time", 10_000),   # ms, SELECT only
)
```

`apply_tool_limits(connection)` runs one `SET SESSION name = value` per
variable, not a combined statement. A server that lacks one (MariaDB has no
`max_execution_time`; error 1193) must not lose the others. Each failed
variable is logged once to the application log at connect time and ignored. The
statements are written to the SQL log with source `<role>.setup`.

Verified in the code: only the SQL Workspace exports (`workspace.py`), so the
10 s `max_execution_time` cannot cut an export. Browser sample data and the
Administration queries are short by design.

## `connector.py` changes

- `_build_connect_kwargs(profile, password, tunnel_local_port, role)` sets
  `conn_attrs = {"program_name": PROGRAM_NAME[role]}`. Everything else (SSL,
  option files, login path, timeouts) is identical for all three roles, so the
  three connections get the same server, user, and settings (story 1).
- `connect(profile, password="", role=WORKSPACE, tunnel_port=None)` stays
  backward compatible: with no `tunnel_port` and a tunnel-enabled profile it
  still creates and owns its own tunnel (used by tests and any single caller).
  `ConnectionSet` passes `tunnel_port` so the secondary connections never own
  the tunnel.
- After `mysql.connector.connect`: run `profile.init_command` (all roles), then
  `apply_tool_limits` (UI and Monitoring), then read the session ID with
  `connection.connection_id` (driver property from the handshake, verified to
  exist in connector 9.7.0; no extra query), and store it on the result.
- `ConnectionResult(connection, tunnel, role, session_id)`. `close()` stops the
  tunnel only if it owns one (`tunnel is not None`). The `ConnectionSet` keeps
  the shared tunnel itself and stops it last.

The SSH tunnel forwarder opens one SSH channel per accepted local socket
(`listen(5)`), so three connections through one tunnel are expected to work
(read in code, not tested; task 1 verifies it with a real tunnel or a unit test
against the forwarder).

## `PasswordVault` (`connection/vault.py`, story 9)

```python
class PasswordVault:
    def __init__(self) -> None:
        self._key = secrets.token_bytes(32)    # random per process
        self._blob: bytes = b""

    def store(self, password: str) -> None: ...
    def reveal(self) -> str: ...               # decode just-in-time
    def clear(self) -> None: ...
```

- The blob is `password_bytes XOR keystream`, where the keystream is
  `SHAKE-256(key || nonce)` expanded to the password length (`hashlib`, stdlib).
  A fresh 16-byte nonce is drawn on each `store()`. Plain XOR with a repeating
  key would leak structure; SHAKE avoids that for the price of three lines. It
  is still obfuscation, not encryption (the key sits in the same process).
- `reveal()` returns a `str` only for the moment of connecting. The caller
  passes it straight to `connect()` and does not keep it. CPython strings
  cannot be wiped, so a short-lived copy may remain in freed memory; that is
  stated in `docs/12-security.md`.
- The vault stores what the user typed at the prompt, or `profile.password` for
  profiles with a stored password (decoded from the profile file by the
  existing code), so one reconnect path serves both. Option-file and
  login-path profiles need no vault entry (the driver reads the file again).
- It never logs, never writes to disk, and has no `__repr__` that shows the
  blob (the default repr is overridden to `PasswordVault(<hidden>)`).
- Existing `utils/obfuscate.py` (machine-keyed, for the profile file) is not
  reused for this; a separate module avoids mixing two threat models.

This also fixes the pre-existing gap noted in the requirements: reconnect used
only `profile.password`, so prompted-password profiles probably could not
reconnect. With the vault they can.

## `ConnectionSet` (`connection/connection_set.py`)

```python
class ConnectionMode(StrEnum):
    THREE = "three"            # normal
    SINGLE = "single"          # UI role runs on the workspace connection

class ConnectionSet:
    profile: Profile
    mode: ConnectionMode
    workspace: ConnectionResult | None
    ui: ConnectionResult | None            # None in SINGLE mode
    monitoring: ConnectionResult | None    # None when unavailable
    vault: PasswordVault

    @classmethod
    def open(cls, profile, password) -> ConnectionSet: ...
    def tool_connection(self) -> ConnectionResult:   # what app.db_connection shows
        return self.ui or self.workspace
    def close(self) -> None: ...
```

### Connect order (`open`)

1. Store the password in the vault.
2. Create the tunnel once if the profile has one.
3. Open **WORKSPACE** first. If this fails, the whole connect fails with the
   original error (same behavior as today; nothing else is opened).
4. Open **UI**. On `mysql.connector.Error`:
   - errno 1203 or 1040 (and any other error): `mode = SINGLE`, `ui = None`,
     log it, and tell the user once ("Could not open a second connection
     (errno 1203). Running in single-connection mode.").
   - Access errors cannot occur here (the first connection just logged in with
     the same credentials), so they are treated like any other failure.
5. Open **MONITORING**. On failure: `monitoring = None`, log it; Monitoring
   later falls back to the UI connection (story 4). No user notification at
   connect time. The Monitoring screen says it when opened.
6. If steps 4 or 5 succeed, record all session IDs in the `SessionRegistry`.

In `SINGLE` mode, step 5 is skipped because opening a third connection to a
server that refused the second is pointless. Monitoring uses the fallback.

The three connects run **one after another**, not in parallel. Parallel connects
would save about two round trips but make error handling and the tunnel harder;
connection time is dominated by the first one (SSL handshake, tunnel). If
measured too slow over a tunnel, task time can add parallelism later.

### Close

`close()` closes Monitoring, UI, then Workspace, then the tunnel. A close of the
Workspace connection while a statement runs is refused (existing
`ConnectionBusyError`), same as today's `refuse_if_connection_busy`.

### Single-connection mode details

- `tool_connection()` returns the Workspace connection. Its guard serializes the
  UI thread against the Workspace worker exactly as today ("Connection busy").
- `_can_poll()` (administration) keeps its meaning for the UI-thread fallback
  path (visible, not lost, `db_connection` not busy). In `THREE` mode live
  refresh does not use it for the busy check at all (it runs on the Monitoring
  connection, see "Administration data loads on the Monitoring connection"). In
  `SINGLE` mode there is no Monitoring connection, loads fall back to the UI-thread path on the
  Workspace connection, and "busy" skips a tick, as today.
- Leaving `SINGLE` mode (Q15b): only on the next manual reconnect, which rebuilds
  all connections with `ConnectionSet.open`. There is no timer that retries the
  UI connection.

## `App` changes (`app.py`)

State:

```python
self.connections: ConnectionSet | None
self.db_connection: ConnectionResult | None        # UI role (or workspace in SINGLE)
self.workspace_connection: ConnectionResult | None
self.monitoring_connection: ConnectionResult | None
self.sessions: SessionRegistry
self.workspace_database: str                       # current DB of the user's session
self.connection_mode: ConnectionMode
```

`apply_connection(profile, connection_set)` replaces `apply_connection(profile,
conn_result)`. It closes the previous set (refusing while a statement runs, as
today), assigns the accessors, runs `detect()` on the **UI** connection (or the
Workspace connection in `SINGLE` mode), and rebuilds the status text. It then:

- resets `workspace_database` to the profile's default database (or the
  Workspace connection's `SELECT DATABASE()`, read once at connect),
- tells the `MonitoringSampler` to restart on the new Monitoring connection if
  it was running,
- starts the `ReconnectSupervisor`.

`server_info.connection_id` now means the UI connection's ID. The four kill
paths stop comparing against it (see "Own sessions and kill rules").

### Connect and reconnect paths

Both `ProfilesScreen._connect_worker()` and `_cli_do_connect()` call
`ConnectionSet.open(profile, password)` on a worker thread. `_cli_do_connect`
currently connects on the UI thread inside `on_mount`; it keeps that (it is a
blocking startup connect with no screen to freeze) but now makes three
connects in a row, so it moves to a worker with the existing
"Connecting..." notification. Task 6 handles that.

Manual reconnect (`action_reconnect`, `X` on the other screens, `Ctrl+Shift+X`
in the Workspace; Q11 "ok"):

1. Refuse while a statement runs (existing check).
2. Stop the supervisor and the sampler thread; close the old set.
3. `ConnectionSet.open(profile, vault.reveal())` on a worker thread.
4. On success: `apply_connection`; reload the visible screen (existing hooks
   `reload_after_reconnect` / `on_screen_resume`); notify, including "session
   state (transaction, variables, temporary tables) was reset".
5. On failure: keep the old set if it is still usable; otherwise report and
   stay in "lost".

There is one manual reconnect and it always does the same thing: **drop all
three connections and open three new ones.** The user thinks of reconnect as
"give me a fresh main session"; the UI and Monitoring connections heal by
themselves (supervisor, below) and never need the user. The same action leaves
`SINGLE` mode (Q15b). No partial restart, no `restore_tool_connections()`.

Consequences, stated so they are no surprise:

- The user's server-side session state (open transaction, session variables,
  temporary tables) is always reset, and the notification says so.
- `X` on another screen does the same as `Ctrl+Shift+X`. When the Workspace
  connection is still **alive**, the other-screen `X` first asks for a
  confirmation ("Reconnect ends your SQL session: open transaction rolled back,
  session settings and temporary tables lost. Continue?"), because that screen
  gives no hint that the user's session is affected. In the Workspace and when
  the Workspace connection is lost, there is no confirmation (the intent is
  clear). **Proposed addition, see R5.**
- After the UI or Monitoring connection gave up, the status text names `X` as the
  way to start fresh.

### Lost-connection state per connection

Today `app.connection_lost` is one flag. It becomes per role:

```python
self.lost: dict[ConnectionRole, LostState]   # LostState: NONE | RECONNECTING(n, max) | LOST
```

- `mark_connection_lost(err)` gains a `role` argument. The existing callers
  (`report_view_error`, `notify_failure(mark_lost=True)`) pass the role of the
  connection the failing code used, by reading it from `ConnectionResult.role`
  where the exception was raised, not by guessing from the screen.
- `app.connection_lost` stays as a read-only property meaning "the connection
  the current screen needs is lost" (`lost[UI]` for UI screens, `lost[WORKSPACE]`
  for the Workspace, in `SINGLE` mode both are the Workspace connection). This
  keeps every `getattr(app, "connection_lost", False)` check and the existing
  live-view stop logic working.
- The status text is built by one function `build_status_text(app)`: base text,
  then optional parts: `SQL session #123`, `single-connection mode`, and per
  role state (`UI connection lost, reconnecting (3/10)`). Colors and the marker
  `●` follow the current `_LOST_MARKER` style.

## `ReconnectSupervisor` (`connection/supervisor.py`, story 7)

One background thread per set (not per connection), started in
`apply_connection`, stopped in `disconnect` and on manual reconnect.

Detection: the supervisor does not poll the server. A role becomes
"needs reconnect" when `mark_connection_lost(err, role)` is called with
category `CONNECTION_LOST` for UI or MONITORING (the existing classifier from
`error-handling-polish`). The Monitoring sampler also reports its own failures
this way, so a lost Monitoring connection is noticed within one sampling
interval even when nobody looks at the screen.

Retry loop for one role (runs on the supervisor thread, never the UI thread):

- Waits 1, 2, 4, 8, then 15 s between attempts, 10 attempts at most (Q13,
  about 2 minutes total). Waits use `Event.wait` so a stop is immediate.
- Each attempt calls `connect(profile, vault.reveal(), role, tunnel_port)`.
  It uses the shared tunnel. If the tunnel itself is dead, the attempt fails;
  tunnel failure is treated like a connection-lost failure.
- **Stop at once** on errors that retrying cannot fix: category
  `ACCESS_DENIED` (errno 1044, 1045, 1698, 3118, 1820), account locked
  (3118), password expired (1862). Report it and give up for that role.
- After every attempt it posts state to the UI thread with
  `app.call_from_thread(app.on_reconnect_state, role, state)`; the status bar
  and the affected screens show `reconnecting (n/10)`.
- On success: the new connection replaces the role's slot **on the UI thread**
  (`call_from_thread`) so no widget ever sees a half-swapped connection. The
  old driver connection is closed there. The visible screen reloads through
  the existing `reload_after_reconnect` hook.
- On giving up:
  - UI role, Workspace alive: `mode = SINGLE`, `db_connection =
    workspace_connection`, notification ("UI connection could not be
    restored; running in single-connection mode"). No half-open connection:
    the failed UI connection object is closed first.
  - Monitoring role: Monitoring falls back to the UI connection (story 4).
  - Workspace also lost: report "server unreachable" once; wait for the
    user's manual reconnect.
- The Workspace role is never retried automatically (Q9). Its loss is only
  recorded and shown.

Edge cases:

- Both UI and Monitoring lost at once (server restart): the supervisor
  retries them one after the other, UI first.
- A role lost while the supervisor is retrying another: queued, no parallel
  retry storms.
- `supervisor.stop()` interrupts a wait but not a connect already in flight;
  it joins with a timeout and the finished connect is discarded and closed if
  the set was replaced meanwhile.

## SQL Workspace (`ui/screens/workspace.py`)

### Uses the Workspace connection

`_execute_in_thread` and `_direct_export_thread` use
`app.workspace_connection` instead of `app.db_connection`. The guard hold per
batch stays (it protects the Workspace connection from the UI-thread cancel
path and from single-mode UI use). The five `db_connection` sites in the file
change as follows:

| Site | Change |
|---|---|
| `_execute_in_thread` | `workspace_connection` |
| `_direct_export_thread` (two places) | `workspace_connection` |
| `_get_autocomplete_cache` | `db_connection` (UI), current DB from `app.workspace_database` |
| `_get_schema_objects_for` | `db_connection` (UI) |

SQL log source stays `workspace`, `workspace.error`, `workspace.direct_export`
(story 10). The UI connection's statements get `ui.` or the existing screen
sources (`browser...`, `administration...`); the sampler's get `monitoring...`.

### Session ID and database tracking

- `StatusBar` text gets `SQL session #<id>` from
  `workspace_connection.session_id`, updated by `_sync_status_bar()` after every
  (re)connect.
- At the end of each batch, still holding the guard, `_execute_statements` runs
  `SELECT DATABASE()` on the Workspace connection (tagged, logged as
  `workspace.session`) and sets `app.workspace_database` via `call_from_thread`.
  When the value changed, `_invalidate_metadata_caches()` is called so the
  autocomplete cache reloads for the new database. Skipped if the batch ended
  with a connection error. Cost: one trivial statement per batch.

### Cancel (story 6, Q12)

Key decision (Q12 and R1): `Ctrl+C` keeps meaning **copy** in the editor and
is not used for cancel at all. Cancel is `F9`.

- Binding: `F9` (priority), action `cancel_statement`, label "Cancel" in the
  footer. One key only (R1 answer): no `Ctrl+Shift+C` alias, because
  `Ctrl+Shift+` combinations are not delivered reliably by every terminal and the
  app must work with any terminal. `F9` is free in the code (`F5` to `F8` and
  `F10` are used) and, like `F5`, needs no special terminal support. This spec
  adds no new `Ctrl+Shift+` binding and leaves the existing ones as they are;
  the portability of those is a separate backlog item
  (`terminal-compatible-keybindings`, see `docs/22-project-status.md`).
- `cancel_statement`:
  1. If no statement runs (`self._running` false): notify "No statement is
     running." and stop.
  2. If `Cancel` was already requested: notify "Cancel already requested."
  3. Set `self._cancel_requested = True`.
  4. Send `KILL QUERY <workspace session id>` through `kill_session(...)` on the
     **UI connection**, on the UI thread (the UI connection is only used by the
     UI thread, so no guard wait). The statement is logged with source
     `workspace.cancel`.
  5. The worker sees error 1317 (interrupted) from the running statement. When
     `_cancel_requested` is set it shows "Statement cancelled" (info style)
     instead of the error, skips the remaining statements of the batch, and
     clears the flag in a `finally`.
- `SINGLE` mode: the UI connection does not exist and the Workspace connection
  is held by the worker, so the cancel cannot use either. The cancel action
  opens a short-lived **control connection** (role `UI`, program name
  `mydba [tui]`), sends `KILL QUERY`, and closes it. This is what the `mysql`
  client does for `Ctrl+C`. If that connection is refused too (the likely reason
  for `SINGLE` mode), the user sees "Cannot cancel: the server accepts only one
  connection for this account. Wait for the statement to finish, or kill it
  from another client." Verified policy; no hang.
- `_running` is set in `_run_in_worker` and `_direct_export` before the worker
  starts and cleared by the worker in a `finally`, both via `call_from_thread`.

`docs/08-sql-workspace.md` currently says `Ctrl+C` interrupts a query; that was never
implemented in code (the editor copies). The doc fix is part of this spec.

### Leaving the Workspace mid-run (story 2)

`WorkspaceScreen` is an installed screen and its worker is created with
`run_worker(..., thread=True)`. The worker already posts results with
`app.call_from_thread(...)` into widgets that stay mounted while the screen is
hidden. Task 1 verifies with a test that a statement started on the Workspace
keeps running and renders its results after `pop_screen()` and return (this is
noted in the requirements as not yet verified for workers).

When a batch finishes and `app.screen is not self`, the worker posts
`app.notify("SQL Workspace: statement finished (3.2 s)")` or `... failed
(1064)`. Cancel works from other screens too, through the Process List's
`KILL QUERY` on the Workspace session (the rules below).

`action_go_back` and screen navigation are unchanged. `reconnect` stays
refused while a statement runs.

## Autocomplete (story 3)

Lookups run on the UI connection and the UI thread (as today). The only
change is where the current database comes from:

- `_get_autocomplete_cache()` no longer runs `SELECT DATABASE()`; it uses
  `app.workspace_database`.
- `app._autocomplete_current_db` keeps recording the database the cache was built
  for. When `workspace_database` changes (see above), caches are invalidated, so
  `USE other_db` takes effect on the next completion.
- Before the first statement, `workspace_database` is the profile default or the
  value read at connect.

## Monitoring (story 4)

### Why the series move out of the widgets

Today `MonitoringSubView` owns `_series`, `_prev`, `_last` and calls
`fetch_snapshot()` itself on the UI thread, driven by the screen's timer. A
background sampler cannot write into widgets from another thread, and the
widgets do not exist until the screen is first opened. So:

```python
@dataclass(slots=True)
class ViewHistory:
    prev: Snapshot | None
    last: Snapshot | None
    series: dict[str, deque[float]]     # per graph key
    extra: list[tuple[str, str]]        # LocksView extras, Replication body

class MonitoringHistory:                 # thread-safe (one Lock)
    def record(self, snapshot: Snapshot, specs_by_view) -> None: ...
    def view(self, view_id: str) -> ViewHistory: ...   # returns a copy
    def reset(self) -> None: ...
```

The graph specs (`_GraphSpec`, `_MetricSpec`) are module-level data used by the
views; the sampler needs the **values** only, so the specs move to a small
`ui`-free module `services/monitoring_specs.py` (pure functions of two
snapshots) and the widgets import them from there. The render code stays in the
widgets.

### One snapshot per tick, shared by all sub-views

Today each sub-view calls `fetch_snapshot()` separately, so one tick costs five
snapshot queries (one per sub-tab). The sampler takes **one** snapshot per tick
and feeds every sub-view's history from it. That is a load reduction, and it
matches `docs/10-monitoring.md` ("one cheap status snapshot per tick"). The
Replication sub-view adds `fetch_replication()` and LocksView's extra metrics
(one extra query) stay as extra reads, on the same Monitoring connection and in
the same tick.

### `MonitoringSampler` (`services/monitoring_sampler.py`)

```python
class MonitoringSampler:
    def __init__(self, history, on_update, on_error): ...
    def start(self, connection: ConnectionResult, interval: int) -> None
    def stop(self) -> None
    def pause(self) / resume(self) / set_interval(n) / sample_now(self)
    def sample_once(self, connection) -> SampleResult   # also used by the fallback
```

- Thread: one daemon `threading.Thread` named `mydba [monitoring]`. Loop:
  `event.wait(interval)`; `if paused: continue`; `sample_once(connection)`;
  `on_update()` which calls `app.call_from_thread(app.on_monitoring_updated)`.
  `Event` commands (`sample_now`, `set_interval`, `stop`) wake the wait, so `R`,
  `I`, and quit react at once.
- `sample_once` uses `connection.guard.hold()` for the whole tick (the
  Monitoring connection is only used here, so this is uncontended; it is kept
  for consistency and for the fallback path).
- Errors: category `CONNECTION_LOST` is reported to the app
  (`mark_connection_lost(err, MONITORING)`), which wakes the supervisor; the
  loop keeps running and resumes with the new connection (`set_connection`)
  after the supervisor restores it. Other errors are shown in the sub-views as
  today (a failed sample becomes `Snapshot.available = False` with its error).
- Start (Q15a and R3): the first time the user opens the Monitoring screen
  (not at connect time). From then on it **runs all the time** until
  disconnect, reconnect, or exit, whichever screen is shown, so the graphs are
  full when the user comes back. Live is on by default and leaving the screen
  never turns it off. `L` still pauses and resumes it on request; the pause
  state is the screen's `_live` flag moved into the sampler, and it survives
  leaving and re-entering the screen.
- History length: 30 minutes, same as today (`_HISTORY_SECONDS`), capped at
  `_HISTORY_SECONDS // interval` samples per series. Changing the interval
  keeps existing samples (as today).

### Screen changes

- `MonitoringScreen` no longer owns the data timer. It owns a **render timer**
  (1 s) that redraws the active sub-view from `MonitoringHistory` while the
  screen is visible, plus an immediate redraw when `on_monitoring_updated`
  arrives. When the screen is hidden nothing is drawn, so background sampling
  costs the UI thread nothing.
- `MonitoringSubView._sample()` is replaced by `refresh_from(history)`. Its
  error rendering and `_render_metrics()` (live/paused text) stay.
- `R` calls `sampler.sample_now()`; `L` toggles pause/resume; `I` calls
  `sampler.set_interval()` (the existing `_cycle_interval(app)` setting logic
  stays).
- On first open: `sampler.start(...)` plus one immediate sample.

### Fallback (Monitoring connection unavailable)

If `app.monitoring_connection` is `None` (refused at connect, or the supervisor
gave up), the screen runs `sampler.sample_once(app.db_connection)` from its
own timer **on the UI thread**, only while the screen is visible and
`_can_poll()` allows it, exactly like today. The screen shows
"Monitoring connection unavailable: sampling on the UI connection while this
screen is open." The history keeps its previous content; the gap while nothing
sampled is not back-filled. Same behavior in `SINGLE` mode (the fallback then
uses the Workspace connection behind its guard, so it can skip a tick with
"busy" while a statement runs, as today).

When the supervisor restores the Monitoring connection, `app` calls
`sampler.set_connection(new)`; if the screen was in fallback it switches back
to background sampling.

### Administration data loads on the Monitoring connection (R3 answer and follow-up)

The Monitoring connection is the background connection: all sampling and all
Administration **data loading** (first load, manual `R`, and live ticks) run
there, on worker threads, so the UI never waits for a query:

- Views affected: every `LiveTableView` (Process List, Connections,
  Transactions, InnoDB Locks, Metadata Locks, Users, and the Performance grids
  built on `PerfGridView`), `ReplicationView`, `InnoDbStatusView`, and the
  `KeyValueView` tabs (Variables, Status).
- Every load (tab opened for the first time, `R`, or a live tick with the screen
  visible, the tab active, and live on) starts a worker thread
  (`run_worker(thread=True)`) that fetches on the Monitoring connection, then
  posts the result to the UI thread with `call_from_thread`. The tab shows its
  existing "Loading..." note while the worker runs.
- A per-view `_fetching` flag prevents stacked fetches (already used by
  `ReplicationView`). The guard on the Monitoring connection serializes
  workers with the sampler; a load waits at most for one sampler tick or one
  other view's query.
- `_fetch()` in the subclasses reads `self.app.db_connection` today. They
  switch to a small helper, `self._connection()`, which returns the connection
  chosen for the current load (Monitoring normally, UI in the fallback). One
  load at a time per view, so one instance attribute is safe.
  `KeyValueView._fetch(connection)` already takes the connection as an argument.
- **Stay on the UI connection and the UI thread:** detail dialogs (statement
  history, grants, lock details), `KILL` and `KILL QUERY` (they must act from
  the tool's UI session and are explicit actions), and the Object Browser.
- **Fallback:** when the Monitoring connection is not available (refused,
  gave up, or `SINGLE` mode), loads run on the UI thread with `db_connection`
  exactly as today (ticks gated by `_can_poll()`, "Connection busy" on `R` in
  `SINGLE` mode while a statement runs).
- **Lost connection:** a `CONNECTION_LOST` error on a worker marks the
  `MONITORING` role (not the UI role). The view keeps its rows, shows
  "Monitoring connection lost, reconnecting (3/10)", skips ticks, and resumes
  by itself when the supervisor restores the connection. `R` during the
  outage shows the same message. It does not turn `_live` off (today it does,
  because nothing restores the connection automatically). If the supervisor
  gives up, the fallback above takes over.
- **Consistency note:** a kill issued from the UI connection and the list
  refreshed on the Monitoring connection are different sessions; the list shows
  the post-kill state on the next load, which `R` after a kill (and the existing
  automatic refresh after a kill) triggers.

## Own sessions and kill rules (stories 5 and 6)

### `SessionRegistry` (`services/sessions.py`)

```python
@dataclass(frozen=True, slots=True)
class OwnSession:
    session_id: int
    role: ConnectionRole

class SessionRegistry:
    def set(self, roles_to_ids: dict[ConnectionRole, int]) -> None
    def role_of(self, session_id: int) -> ConnectionRole | None
    def label(self, session_id: int) -> str | None   # "your SQL Workspace session", ...
    def marker(self, session_id: int) -> tuple[str, str] | None  # (glyph, style)
```

Fed by `apply_connection` and by every successful reconnect (a new connection
has a new ID). It uses the IDs the app knows, so it works when
`session_connect_attrs` is unavailable (as the requirements ask). The Program
column from `performance_schema` stays as extra information.

### Marking

Revised after the first real-app look (2026-12-06): a glyph prefix inside the `Id`
cell shifted the numbers right, so the icons now live in **their own narrow
column**, and every session gets one: `▶` orange for the user's SQL Workspace
session, `◆` orange for the UI and Monitoring sessions, `●` gray for all other
sessions. More kinds (MySQL or Aurora internal sessions) can get their own glyph
and color later in `SessionRegistry.icon()`. The info line carries the legend
("▶ your SQL Workspace session  ◆ mydba tool sessions  ● other sessions").
- Process List: an icon column in front of `Id`. The session detail view adds a
  line "your SQL Workspace session" / "mydba UI session" / "mydba Monitoring
  session".
- Transactions: an icon column in front of the first column (for the
  connection). InnoDB Locks and Metadata Locks: an icon column in front of each of
  `Waiting PID` and `Blocking PID`.
- Row rendering reads `app.sessions`; no service changes are needed beyond
  passing the registry to the table builders.

### Kill rules

One shared function, `check_kill(sessions, session_id, query_only) ->
KillDecision`, replaces the four `own_id = server_info.connection_id` blocks in
`administration.py` (lines near 949, 1172, 1298, 1418):

| Target | `KILL QUERY` | `KILL` |
|---|---|---|
| UI or Monitoring session | Refused ("mydba's own tool session") | Refused |
| SQL Workspace session | Allowed, confirmation: "This is your own SQL Workspace session. Cancel the running statement?" | Allowed, strong confirmation: "This ends your SQL session: open transaction rolled back, session settings and temporary tables lost." |
| Any other session | Allowed, existing confirmation | Allowed, existing confirmation |

The kill itself always runs on the UI connection (never on the Workspace
connection). In `SINGLE` mode a kill of the Workspace session from the Process
List is refused with the same "cannot cancel in single-connection mode" message
as `F9`, since the only connection is the one running the statement. (The control
connection described under Cancel is used there too, if it can be opened.)

## Status bar and screens

`build_connection_status()` keeps its signature for the base text and gains
optional parts, assembled in `app.build_status_text()`:

```
PROD profile | MySQL 8.4 | Primary | db | user | SQL session #123 | single-connection mode
[red]● UI connection lost, reconnecting (3/10)[/red]
```

- `SQL session #id`: always, from the Workspace connection.
- `single-connection mode`: only in `SINGLE` mode, in a warning color.
- Lost and reconnecting parts: one per affected role. Wording names the
  connection, as required ("the status bar SHALL say which connection").
- `reconnect_hint()` in `ui/errors.py` stays as is (same keys); its text for
  the UI connection says "reconnecting automatically" when the supervisor is
  active, and gives the key only after it gave up.

## Logging (story 10)

- SQL log: the `source` string identifies the connection. Existing sources
  already start with `workspace`, `browser`, `administration`, `monitoring` for
  most calls; the sampler uses `monitoring.*`, and the setup statements use
  `<role>.setup`, the cancel `workspace.cancel`. Task 8 checks every `log_sql`
  call site and adds a test that no service logs with a source that implies the
  wrong role.
- App log events (never credentials): connect (role, `program_name`, session
  ID), disconnect, each reconnect attempt (role, n/10, result, errno), loss
  (role, errno, source), give-up, mode switch (`THREE` to `SINGLE`), cancel
  requests. They reuse `log_event`/`log_error`.

## Error handling

- Uses the existing `classify()`; no new categories. Auto-reconnect decisions
  depend on `ErrorCategory.CONNECTION_LOST` vs `ACCESS_DENIED`, plus the specific
  errnos 3118 and 1862 (account locked, password expired), added to the classifier
  table if missing (task 2).
- A tool-limit hit (1205 lock wait, 3024 max_execution_time) is category
  `TIMEOUT` today and shown in the shared format. The hint text is extended for
  the UI connection: "The tool stops waiting after 5 s (locks) or 10 s
  (queries)."
- The UI thread can still block for up to 10 s on a slow `SELECT` (it runs
  synchronously, as today). Moving UI-connection queries to workers is a
  separate, larger change and out of scope. The limits make the worst case
  bounded.

## Testing

Mostly offline: a `FakeConnection` (already the pattern in `tests/connection`)
stands in for the driver; real-server tests are manual.

- `tests/connection/test_roles.py`: program names; limits applied only on UI
  and Monitoring, after the init command; a missing variable (1193) does not
  stop the others.
- `tests/connection/test_connection_set.py`: open order and results; Workspace
  failure fails everything; UI refused (1203, 1040) gives `SINGLE`;
  Monitoring refused keeps `THREE` with `monitoring=None`; one tunnel shared
  and stopped last; close order and no half-open connection when a later
  connect fails.
- `tests/connection/test_vault.py`: round trip; the blob never contains the
  plain password bytes; `repr` hides it; two vaults differ; `reveal()` after
  `clear()`.
- `tests/connection/test_supervisor.py`: backoff schedule (1, 2, 4, 8, 15),
  10 attempts, stop at once on access errors, success swaps the connection on
  the UI thread, give up goes to `SINGLE` or Monitoring fallback, nothing is
  retried for the Workspace role, `stop()` interrupts a wait. Uses a fake clock
  (injected `wait` function) so tests are instant.
- `tests/services/test_monitoring_sampler.py`: one snapshot per tick feeds all
  sub-view histories; pause and resume; interval change; `sample_now`; history
  cap; lost connection reported once; the thread stops cleanly; fallback uses
  `sample_once` on the UI connection.
- `tests/services/test_sessions.py`: registry mapping, markers, labels; kill
  decisions for every row of the table, including `SINGLE` mode.
- `tests/ui/test_workspace.py`: routing (executes on the Workspace
  connection, autocomplete on the UI connection); `workspace_database` updates
  after `USE`; `F9` cancel (flag, KILL QUERY on the UI
  connection, "cancelled" result, remaining statements skipped); cancel with
  nothing running; `Ctrl+C` with and without selection still copies and never
  cancels; results arrive after leaving and returning; finish notification;
  session ID shown and updated after reconnect.
- `tests/ui/test_monitoring.py`: updated to the history model; background
  samples show when the screen is first rendered after leaving; fallback
  message; `L`, `R`, `I`.
- `tests/ui/test_administration.py` and `test_polling.py`: marking in the four
  tabs with legend; kill refusals and confirmations; first load, `R`, and live
  ticks run on a worker with the Monitoring connection (the UI thread never
  calls the driver), while details and kills use the UI connection; a running Workspace statement does
  not block live ticks in `THREE` mode; fallback to the UI-thread path when the
  Monitoring connection is missing and in `SINGLE` mode (busy skips a tick);
  `CONNECTION_LOST` on a worker marks the Monitoring role and live stays on.
- `tests/ui/test_reconnect.py`: manual reconnect always rebuilds all three (also leaves `SINGLE` mode), confirmation on other screens only while the Workspace is alive,
  prompted-password reconnect works via the vault, refusal while running.
- `tests/connection/test_guard.py` stays as it is.

Manual check on a real server (the user runs it, per the workflow): long
`SELECT SLEEP(60)` in the Workspace while browsing and watching Monitoring;
`F9` cancel; open a transaction in the Workspace and confirm the Browser does
not see its settings; kill the UI connection from another client and watch the
auto-reconnect; set `max_user_connections = 1` for a test user to see
single-connection mode.

## Risks

- **Three connections count against `max_user_connections`.** Handled by
  single-connection mode; documented in `docs/05-connection-manager.md` so
  DBAs can raise limits for service accounts.
- **Threads on the Monitoring connection and the C driver.** The sampler
  thread and the Administration data-load workers use the Monitoring
  connection, always behind its guard, so only one runs at a time (the others
  wait). No widget is touched from these threads (everything goes through
  `call_from_thread`). The earlier segfault was concurrent use of one
  connection; the guard prevents that. Covered by a stress test that runs the
  sampler, several fake live views, and UI queries together on fake
  connections that assert no overlapping use.
- **Admin queries and the 10 s limit.** Administration queries on the Monitoring
  connection are now subject to `max_execution_time = 10 s` (they already were
  on the UI connection). A very slow Performance grid on a huge server can hit
  it and show the shared timeout error with the hint. Accepted; no per-query
  override in this spec.
- **Waiting behind the sampler.** A live tick can wait for the sampler's current
  tick. Both are short; the view simply shows the new data a moment later.
- **Replacing a connection at runtime.** Swaps happen only on the UI thread via
  `call_from_thread`, never while a worker holds the old guard (the old
  connection is closed after the guard is acquired).
- **Metadata caches.** A new UI connection or a changed Workspace database
  invalidates autocomplete caches. The Object Browser tree reloads on
  `reload_after_reconnect` as today.
- **History semantics change.** One shared snapshot per tick changes the first
  sample of every sub-view (all seed together). No visible difference except
  fewer queries.
- **`KILL QUERY` race.** If the statement finishes just before the kill arrives,
  `KILL QUERY` hits no running statement (harmless) or, in the worst case, the
  next statement the worker has just started. The worker clears
  `_cancel_requested` per statement start and ignores a late 1317 with no
  request pending; the window is a few milliseconds and the same as the
  `mysql` client's.
- **Tunnel with three channels.** Verified in task 1 before the rest is built
  on it (see below).

## Spikes (task 1 verifies before the build)

1. Tunnel: three MySQL connections through one `tunnel.py` forwarder.
2. Workspace worker keeps running and posts results while its screen is hidden
   (installed screen); notification works.
3. `connection.connection_id` is correct for the C extension and the pure
   Python driver; `HAVE_CEXT` is true in this environment.
4. `F9` reaches the app in the user's terminal and is not taken by the
   terminal or macOS (log the key event once; the result goes into
   `docs/04-navigation.md`). If a macOS function-key setting blocks it, the
   docs say to use `fn+F9`, like `F5` to `F8`.

## Spike results and implementation notes (2026-12-06)

Spikes (task 1):

1. **Tunnel:** a unit test against `SshTunnel` with local sockets and a fake
   transport shows three accepted sockets each get their own SSH channel
   (`tests/connection/test_tunnel.py`). Not tested against a real SSH host; it is
   in the manual checklist.
2. **Workspace worker while the screen is hidden:** results are posted with
   `call_from_thread` into widgets that stay mounted while the installed screen is
   hidden; the finish notification is verified in unit tests. Verified live only in
   the manual checklist.
3. **Session ID:** `connection.connection_id` of the C extension matches the ID the
   server reports in `performance_schema` (checked against a local MySQL: the three
   sessions showed as `mydba [sql workspace]`, `mydba [tui]`, `mydba [monitoring]`).
4. **`F9`:** free in the app; reaches a Textual app as `f9` (pilot test). Whether the
   user's terminal or macOS takes it is part of the manual checklist.

Checked against a real local MySQL during the build (script, not committed): three
connections with the right program names; limits only on UI and Monitoring; a user
variable and `sql_mode` set on the Workspace connection are invisible to the UI
connection; tool queries took 3 ms while `SELECT SLEEP(30)` ran on the Workspace;
`KILL QUERY` from the UI connection ended the sleep; the sampler filled the history;
killing the UI connection and running the supervisor restored it with a new session.

Differences from the design text above (the code is the truth):

- **Monitoring outage:** while the Monitoring connection is being reconnected,
  Administration loads (first load, `R`, ticks) use the UI connection on the UI
  thread (the fallback path) instead of skipping ticks. This keeps `R` working during
  the outage. Live updates stay on.
- **`SINGLE` mode:** when the UI connection is given up but the Monitoring connection
  is alive, the Monitoring connection is kept (it keeps serving sampling and loads).
- **SQL log source:** the connection role is appended as `@role` (for example
  `administration.processlist@monitoring`) unless the source already starts with the
  role name. It is taken from the connection the thread used last.
- **Process List mark:** the glyph is a prefix inside the `Id` cell (not a new
  column).
- **Kill in `SINGLE` mode:** killing the Workspace session from the Process List is
  refused (it is the tool's only connection). `F9` still cancels, through the control
  connection.

## Documentation Updates

Aligned with the design on 2026-12-06 (ADR-0008 as Proposed, the architecture
and user docs, README, ROADMAP, project status). `CHANGELOG.md` is updated at
close-out, when the behavior ships. The last task re-checks every doc against
the built behavior. As listed in the requirements (story 12): ADR-0008 (draft
below), the "Superseded
in part by ADR-0008" line on ADR-0002, `docs/02-architecture.md`,
`04-navigation.md` (Multiple Sessions, Reconnect, the cancel key; remove the
`Ctrl+C` interrupt claim), `05-connection-manager.md`, `07-administration.md`,
`08-sql-workspace.md` (the old "Ctrl+C interrupts" section replaced),
`10-monitoring.md`, `12-security.md`, `18-decision-log.md`, `README.md`,
`ROADMAP.md`, `CHANGELOG.md`, and `docs/22-project-status.md`.

## Decisions

| # | Decision | Why |
|---|---|---|
| D1 | `app.db_connection` stays the UI-role connection; add `workspace_connection` and `monitoring_connection`. | About 50 call sites keep working; single-connection mode needs no special casing. |
| D2 | Open the three connections in order (Workspace, UI, Monitoring), one after another. | Simple error handling; the Workspace failure is the real failure. |
| D3 | One `ReconnectSupervisor` thread for the set, not one per connection. | No retry storms; one place for the backoff and give-up rules. |
| D4 | The sampler takes one snapshot per tick for all sub-views. | Lower load than five snapshots per tick; matches the docs. |
| D5 | Series and previous snapshots live in `MonitoringHistory`, not in widgets. | A background thread cannot write widgets; the screen may not exist yet. |
| D6 | In-memory password: random per-process key, SHAKE-256 keystream, new nonce per store. | Stronger than a repeating XOR for three lines of code; still honest obfuscation. |
| D7 | Cancel is `F9` only; `Ctrl+C` stays copy. | Q12 and R1 answers; `F9` works on every terminal, `Ctrl+Shift+C` does not. |
| D8 | One manual reconnect (`X` and `Ctrl+Shift+X`): drop all three connections and open three new ones. UI and Monitoring heal themselves and never need the user. | The user's mental model is "a fresh main session"; simpler code (no partial restart). |
| D9 | Cancel in `SINGLE` mode uses a short-lived control connection, and says so when that is refused. | The only way to cancel when the single connection is busy; same as the `mysql` client. |
| D10 | Monitoring sampling starts on first open and then runs all the time until disconnect; live is on by default (Q15a, R3). | No extra load for users who never open it; graphs are ready when the user returns. |
| D11 | The Monitoring connection is the background connection: the sampler plus every Administration data load (first load, `R`, live ticks) on worker threads. Details, kills, and the Object Browser stay on the UI connection. | R3 answer and follow-up: all sampling and data loading goes to the Monitoring connection; the UI never waits on a query. |
| D12 | Live views fetch through `self._connection()`, set per refresh, instead of reading `app.db_connection` directly. | Small mechanical change in about 10 `_fetch` bodies; one worker path for all live views. |

## Review Points (all answered 2026-12-06 and applied)

R1. **Cancel keys.** Confirm `F9` as the primary key with `Ctrl+Shift+C` as the
    secondary one (D7), or choose another primary. `Ctrl+Shift+C` alone would not
    work in Terminal.app, plain xterm, or on Linux terminals that use it for
    copy. Recommended: both, `F9` shown in the footer.
    Answer: Use F9 as a primary key and no Ctrl+Shift+C option. Let's keep the things simple and sure that it will work.
    Applied: F9 only (D7).
R2. **`X` behavior (D8).** Answered "ok" to the first proposal, then corrected
    (2026-12-06): reconnect is about the user's main session; the background
    connections take care of themselves; to keep it simple, `X` drops all three
    connections and opens three new ones.
    Applied: D8 rewritten; `restore_tool_connections()` removed.
R3. **Monitoring fallback gap.** While Monitoring falls back to the UI
    connection, the history has gaps for the time the screen was closed. Accept
    (recommended), or add a note on the graphs ("no data while the screen was
    closed")?
    Answer: Since we now have a dedicated connection for monitoring, why don't we runn the monitoring sampling all the time (after the initial opening on the Monitoring widnow, live is on by default and stays on) in the background so we have ready graphs when we open the window. Also, live updates from Administration tools should use the monitoring connection not to block the UI. So, the monitoring connection = backgroud sampling connection.
    Applied: sampler runs all the time after first open; Administration data
    loads, including manual `R`, run on the Monitoring connection (D10 to D12).
R4. **Tool limits visible?** Show "tool queries stop after 5 s lock waits and
    10 s" in the Monitoring and Administration footers or the help screen, or
    only document it? Recommended: document only, plus the hint text on a
    timeout error.
    Answer: document only
    Applied: docs only, plus the timeout hint text.

R5. **Confirmation on `X` outside the SQL Workspace (new, proposed).** Because `X`
    now always ends the user's SQL session, `X` on the Object Browser,
    Administration, or Monitoring asks for confirmation while the Workspace
    connection is alive. Accept (recommended) or drop the confirmation?
    Answer: accepted (kept after the real-app test, 2026-12-06).

## ADR-0008 Draft (to be written to `docs/adr/ADR-0008-three-connections.md`)

> **ADR-0008: One Server, Three Connections**
> Status: Accepted. Date: 2026-12-06 (the final text is `docs/adr/ADR-0008-three-connections.md`).
> Supersedes in part: ADR-0002 (the "exactly one database connection" rule).
>
> **Context.** ADR-0002 chose one connection per process to match the `mysql`
> client and to keep the model simple. In use, one connection means a long
> statement in the SQL Workspace blocks the rest of the tool, the tool's own
> queries run inside the user's transaction and session settings, one failure
> stops everything, and Monitoring can only sample while its screen is shown.
> A guard (`error-handling-polish`) had to be added because concurrent use of
> one connection crashes the MySQL C driver.
>
> **Decision.** A `mydba` process still connects to exactly one server. It opens
> three connections to it, each with one job (the first two with one thread each, the third used by
> the sampler thread and short-lived workers behind a guard):
> `mydba [sql workspace]` (the user's session), `mydba [tui]` (browser,
> Administration details and kills, autocomplete, kill and cancel), and
> `mydba [monitoring]` (background sampling and Administration data loading). The UI and Monitoring connections carry fixed
> limits (lock waits 5 s, `max_execution_time` 10 s), reconnect automatically
> (10 attempts, 1 to 15 s backoff), and fall back to single-connection mode
> when they cannot be kept. The Workspace connection reconnects only on request
> because it holds the user's session state.
>
> **Kept from ADR-0002.** One server per process; no connection switching or
> tabs; reconnect goes to the same profile; changing servers starts a new
> process.
>
> **Consequences.** Three server connections per user (documented for
> `max_user_connections`); sessions are labeled `mydba-*` and marked in the
> Process List; passwords for reconnect live in memory in obfuscated form;
> the guard stays on every connection as a safety net.
>
> **Alternatives.** Keep one connection and the guard (rejected: the
> problems above). Two connections (rejected: Monitoring would share the UI
> thread and could not sample in the background). Connection pool (rejected:
> no need for more than one connection per role).
