# Connection Model Tasks

Status: Done, 2026-12-06 (689 tests; `make format lint typecheck test` pass). Manual checklist confirmed by the user; docs closed out.
Spec: `requirements.md` (stories 1 to 12), `design.md` (decisions D1 to D12).

Execution plan: Kiro implements tasks 1 to 15 in one run, ticking each box as it
finishes, then runs `make format lint typecheck test`. You then run `make all`
and try the manual checklist (task 16, with Kiro recording findings). After you
confirm, Kiro does task 17 (docs close-out) and proposes one commit message.
This spec touches the connection layer, `app.py`, and four screens. If a task
turns out much larger than expected, or a spike (task 1) contradicts the design,
Kiro stops at that task boundary and reports instead of pushing on.

Use the Makefile for everything: `make lint`, `make typecheck`, `make test`,
`make all`. Kiro never runs `make run`.

Server targets are MDBA-0024: MySQL 8.0, 8.4, 9.7+ with Percona and Aurora
first-class. The tool limits skip a missing variable (best-effort for 5.7 and
MariaDB), but add no version-specific code beyond that.

Docs were aligned with this design on 2026-12-06 (ADR-0008 as Proposed,
architecture, user docs, README, ROADMAP, project status). `CHANGELOG.md` is
written at close-out. Task 17 re-checks every doc against what was built.

- [x] 1. Spikes (verify the design's assumptions before building on them)
  - Tunnel: three MySQL connections through one `connection/tunnel.py`
    forwarder (unit test against the forwarder with local sockets, plus a note
    for the manual checklist if a real SSH host is needed).
  - Workspace worker: a statement started with `run_worker(thread=True)` on the
    installed `WorkspaceScreen` keeps running and posts results after
    `pop_screen()`; results are visible on return (Textual `run_test` pilot).
  - `connection.connection_id` is the right session ID for the C extension
    (`HAVE_CEXT` is true here) and for the pure Python driver (use a fake or
    the driver attribute; no server is available offline).
  - `F9` is free in the app (grep done: yes) and reaches a Textual app as
    `f9`; record the macOS function-key note for the docs.
  - Done when: each result is written in a short "Spike results" section at the
    end of `design.md`. If one fails, stop and report; do not continue.
- [x] 2. Roles, tool limits, connector changes (stories 1, 2, 3, 5, 10)
  - Create `connection/roles.py`: `ConnectionRole`, `PROGRAM_NAME`,
    `TOOL_LIMITS`, `apply_tool_limits()` (one `SET SESSION` per variable,
    ignore and log a missing variable, SQL log source `<role>.setup`).
  - `connection/connector.py`: `connect(profile, password, role, tunnel_port)`
    keeps the old signature working; `program_name` per role; run the init
    command on every role, then the limits on UI and Monitoring only; read
    `session_id`; `ConnectionResult` gains `role` and `session_id`; `close()`
    stops a tunnel only when it owns one.
  - Done when: existing connector tests still pass unchanged where they test
    the single connection (`program_name` expectations updated for the
    Workspace role); the init command runs before the limits.
  - Test: `tests/connection/test_roles.py` and updates to
    `tests/connection/test_connector.py` (program names, order of init and
    limits, limits only on UI and Monitoring, missing variable 1193 does not
    stop the others, session ID stored, tunnel ownership).
- [x] 3. Error classifier additions (story 7)
  - `services/errors.py`: make sure errno 3118 (account locked) and 1862
    (password expired) classify as `ACCESS_DENIED`; extend the timeout hint for
    1205 and 3024 with "The tool stops waiting after 5 s (locks) or 10 s
    (queries)" only when the source is a tool connection.
  - Done when: the supervisor can decide "stop at once" from the category plus
    errno alone.
  - Test: additions to `tests/services/test_errors.py`.
- [x] 4. `PasswordVault` (story 9)
  - Create `connection/vault.py` as in the design: random per-process key,
    SHAKE-256 keystream, new nonce per `store()`, `reveal()`, `clear()`, hidden
    `repr`.
  - Done when: no plain-text copy of the password is kept by the tool object
    (checked by inspecting the vault's attributes), never logged.
  - Test: `tests/connection/test_vault.py` (round trip, blob does not contain
    the password bytes, two vaults differ, repr hides it, `reveal` after
    `clear`, empty password, non-ASCII password).
- [x] 5. `ConnectionSet` (stories 1, 7, 8)
  - Create `connection/connection_set.py`: `ConnectionMode`, `ConnectionSet`,
    `open()` (order Workspace, UI, Monitoring; one shared tunnel; vault),
    `tool_connection()`, `close()` (Monitoring, UI, Workspace, tunnel),
    and the replace-connection helpers the supervisor uses. A manual reconnect
    is `close()` plus a new `open()`, which also leaves `SINGLE` mode.
  - `connection/__init__.py` exports the new names.
  - Done when: UI refused (1203, 1040, any error) gives `SINGLE` with no
    Monitoring attempt; Monitoring refused keeps `THREE` with
    `monitoring=None`; a failure at any step closes what was opened and the
    tunnel; the Workspace failure fails `open()` with the original error.
  - Test: `tests/connection/test_connection_set.py` (all of the above, close
    order, shared tunnel stopped last, reopen after `SINGLE` mode).
- [x] 6. `SessionRegistry` and kill rules (stories 5, 6)
  - Create `services/sessions.py`: `SessionRegistry` (`set`, `role_of`,
    `label`, `marker`) and `check_kill(registry, session_id, query_only, mode)`
    returning a decision (allowed, refused with reason, confirmation text).
  - Done when: every row of the design's kill table is covered, including
    `SINGLE` mode.
  - Test: `tests/services/test_sessions.py`.
- [x] 7. App state, status bar, connect and reconnect paths (stories 1, 5, 7, 8)
  - `app.py`: `connections`, `db_connection` (UI role or Workspace in `SINGLE`),
    `workspace_connection`, `monitoring_connection`, `sessions`,
    `workspace_database`, `connection_mode`, per-role `lost` state with
    `mark_connection_lost(err, role)`, read-only `connection_lost` property,
    `build_status_text()` (session ID, single-connection mode, per-role lost or
    reconnecting).
  - `apply_connection(profile, connection_set)`: close the previous set
    (refusing while a statement runs), detect on the UI connection (Workspace
    in `SINGLE`), fill the registry, reset `workspace_database`.
  - `profiles.py` `_connect_worker()` and `_cli_do_connect()` use
    `ConnectionSet.open()`; the CLI connect moves to a worker with a
    "Connecting..." notification. Prompted passwords go into the vault.
  - Manual reconnect (`Ctrl+Shift+X`, `X`): always drop all three connections
    and open three new ones; notify that the SQL session state was reset. `X`
    outside the SQL Workspace asks for confirmation while the Workspace
    connection is alive. Reconnect uses the vault, so prompted-password
    profiles work, and it leaves `SINGLE` mode.
  - Update `ui/errors.py` callers of `mark_connection_lost` to pass the role of
    the connection that failed (from `ConnectionResult.role`).
  - Done when: the app runs with `app.db_connection` in all existing screens
    unchanged; the status bar shows the session ID and the mode.
  - Test: update `tests/ui/test_reconnect.py` (always rebuilds all three,
    confirmation rules, vault reconnect, refusal while running), `tests/ui/test_errors.py`
    (`mark_connection_lost` per role, status text parts), and
    `tests/ui/test_screens.py` as needed.
- [x] 8. `ReconnectSupervisor` (story 7)
  - Create `connection/supervisor.py`: one background thread per set, backoff
    1, 2, 4, 8, 15 s (injectable wait for tests), 10 attempts, stop at once on
    access errors, UI first when both are lost, never retries the Workspace
    role, `stop()` interrupts a wait, a connect in flight is discarded and
    closed if the set was replaced.
  - App hooks: `on_reconnect_state(role, state)`, replace the connection on the
    UI thread, reload the visible screen, give-up handling (`SINGLE` mode with
    notification for UI; fallback for Monitoring; "server unreachable" when the
    Workspace is also lost).
  - Start in `apply_connection`, stop in `disconnect` and manual reconnect.
  - Test: `tests/connection/test_supervisor.py` with a fake clock and fake
    connections (schedule, stop on access errors, success swap, give up for
    each role, no Workspace retry, stop interrupts).
- [x] 9. SQL Workspace: routing, session ID, current database (stories 1, 3, 5)
  - `workspace.py`: execute, explain, and direct export use
    `workspace_connection`; autocomplete uses `db_connection` and
    `app.workspace_database`.
  - Session ID in the status bar, updated after reconnect.
  - At the end of each batch (still holding the guard, skipped on connection
    errors) run `SELECT DATABASE()`, set `workspace_database`, and invalidate
    the metadata caches when it changed.
  - Done when: after `USE other_db` in the Workspace, completion offers
    `other_db`'s tables.
  - Test: `tests/ui/test_workspace.py` and `tests/ui/test_autocomplete.py`
    (routing, database tracking, session ID).
- [x] 10. SQL Workspace: cancel with `F9`, leaving mid-run (stories 2, 6)
  - Binding `F9` (priority) "Cancel" and `action_cancel_statement`; `_running`
    and `_cancel_requested` flags; `KILL QUERY <workspace id>` on the UI
    connection, source `workspace.cancel`; late-1317 handling; skip remaining
    statements; "Statement cancelled" result; "No statement is running."
  - `SINGLE` mode: short-lived control connection for the `KILL QUERY`, with
    the clear message when it is refused.
  - Notification when a batch finishes while another screen is shown.
  - `Ctrl+C` is not bound to cancel; confirm it still copies with a selection.
  - Done when: `F9` cancels a running fake statement and the flags reset; the
    worker keeps running and renders after leaving the screen (spike 1).
  - Test: `tests/ui/test_workspace.py` (cancel paths, no-op, double request,
    `SINGLE` control connection success and refusal, finish notification,
    `Ctrl+C` unchanged).
- [x] 11. Monitoring: specs, history, sampler (story 4)
  - Create `services/monitoring_specs.py` (graph and metric specs as pure
    functions, moved out of the screen), `services/monitoring_sampler.py`
    (`MonitoringHistory`, `MonitoringSampler`, `sample_once`), as in the design:
    one snapshot per tick for all sub-views, extras (Locks, Replication) in the
    same tick, daemon thread with `Event` wake-ups, pause, resume, interval,
    `sample_now`, history cap, lost-connection reporting, `set_connection`.
  - Done when: the sampler runs with fake connections and produces the same
    series the widgets produced before for the same snapshots.
  - Test: `tests/services/test_monitoring_sampler.py`.
- [x] 12. Monitoring screen on the sampler (story 4)
  - `ui/screens/monitoring.py`: sampler starts at the first open and then runs
    all the time with live on; the screen draws from `MonitoringHistory` with a
    render timer and on `on_monitoring_updated`; `L`, `R`, `I` call the
    sampler; the pause survives leaving the screen.
  - Fallback when the Monitoring connection is missing: sample on the UI (or
    Workspace in `SINGLE`) connection while the screen is shown, with the
    on-screen note.
  - Done when: leaving the screen for a minute and returning shows graphs with
    data for that minute (test with a fake clock and fake connection).
  - Test: update `tests/ui/test_monitoring.py` and
    `tests/services/test_monitoring.py` as needed.
- [x] 13. Administration: data loading on the Monitoring connection (story 4)
  - `LiveTableView` (including Users and the `PerfGridView` grids),
    `ReplicationView`, `InnoDbStatusView`, and `KeyValueView` (Variables,
    Status): every load (first load, `R`, live tick) starts a worker thread that
    fetches on `monitoring_connection` and posts the result with
    `call_from_thread`; `_fetching` flag in every view; `_fetch` bodies use
    `self._connection()`.
  - Detail screens, kills, and the Object Browser stay on the UI connection and
    thread. After a kill, the list reloads on the Monitoring connection.
  - Fallback to the existing UI-thread path (`_can_poll`) when the Monitoring
    connection is missing or in `SINGLE` mode.
  - `CONNECTION_LOST` on a worker marks the Monitoring role; the view keeps its
    rows, shows the reconnecting state, skips ticks, and resumes by itself.
  - Done when: no driver call for list data happens on the UI thread during a
    first load, `R`, or live tick in `THREE` mode (asserted in tests with thread-checking fake connections).
  - Test: `tests/ui/test_administration.py`, `tests/ui/test_polling.py`,
    `tests/ui/test_live_view_errors.py` as described in the design.
- [x] 14. Administration: marking and kill rules (stories 5, 6)
  - Mark the tool's sessions in the Process List (`▶` Workspace, `●` UI and
    Monitoring, not by color alone) with the legend in the info line, and in
    Transactions, InnoDB Locks, and Metadata Locks (waiting and blocking IDs);
    the detail views say which session it is. Display only: sorting and
    filtering still use the plain ID.
  - Replace the four `own_id = server_info.connection_id` checks with
    `check_kill`; confirmations as in the design table; kills run on the UI
    connection.
  - Done when: the UI and Monitoring sessions cannot be killed, the Workspace
    session needs its confirmation, other sessions behave as before.
  - Test: `tests/ui/test_administration.py` (marks in four tabs, legend,
    detail text, each kill decision).
- [x] 15. Logging audit and full run (story 10)
  - Check every `log_sql` call site: the `source` names the connection
    (`workspace...`, `browser...`, `administration...`, `monitoring...`,
    `<role>.setup`); add a test for the sources that matter.
  - App log events (connect with role, program name and session ID; each
    reconnect attempt; loss; give-up; mode switch; cancel); never credentials
    (test with a password in the profile).
  - Add the stress test: sampler, several fake live views, UI queries, and a
    Workspace statement together on fake connections that fail on overlapping
    use of one connection.
  - Run `make format lint typecheck test`; fix everything.
  - Done when: all four pass; the test count and the result are recorded in
    `docs/21-project-status.md`.
- [x] 16. Manual checklist (you run `make all`; Kiro records findings)
  - Long statement: `SELECT SLEEP(60)` in the Workspace; browse the Object
    Browser, open Administration with Process List live on, and watch
    Monitoring; nothing shows "Connection busy" and the UI stays responsive.
  - Process List marks the three `mydba-*` sessions; the Workspace status bar
    shows its session ID.
  - `F9` cancels the sleep; `Ctrl+C` in the editor still copies.
  - Start a long statement, leave the Workspace: a message says it keeps running;
    when it finishes, a message stays on whatever screen is open until you press `Ctrl+N`.
  - `BEGIN` and `SET SESSION` in the Workspace; the Object Browser and
    Monitoring are not affected.
  - Leave Monitoring for a few minutes; come back to full graphs. Pause with
    `L`, leave and return: still paused.
  - Kill the UI connection from another client: the status bar shows
    reconnecting, then the tool recovers by itself. Same for the Monitoring
    connection.
  - Try killing a UI or Monitoring session in the Process List (refused) and
    the Workspace session (confirmation).
  - A user with `max_user_connections = 1`: single-connection mode, clear
    notification, `X` later (after the limit is raised) opens all three again.
  - `X` outside the SQL Workspace asks for confirmation; in the Workspace
    `Ctrl+Shift+X` does not; both give a new session ID.
  - Profile with a prompted password: connect, drop the connection, reconnect
    with `Ctrl+Shift+X` and with `X`.
  - SSH tunnel profile (if available): all three connections work.
  - Done when: findings are recorded here and any bug found is fixed.
- [x] 17. Docs close-out (after you confirm)
  - Re-check every doc against the built behavior and fix drift: ADR-0008
    (status Accepted), `docs/adr/ADR-0002` status line, `docs/architecture.md`,
    `navigation`, `connection-manager`, `administration`, `sql-workspace`,
    `monitoring`, `security`, `configuration` if settings changed,
    `coding-standards`, `decision-log`, `developer-guide`, `spec-driven-development`,
    `README.md`, `ROADMAP.md`, `docs/21-project-status.md`.
  - Write `CHANGELOG.md` entries under `[Unreleased]` (three connections,
    background Monitoring, Administration live refresh off the UI thread,
    `F9` cancel, session marking, auto-reconnect, single-connection mode,
    in-memory password handling).
  - Update the Active and Completed Specs sections of
    `docs/21-project-status.md`; tick the boxes here.
  - Provide one commit message covering code and docs. Do not commit.
