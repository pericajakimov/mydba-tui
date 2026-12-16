# Connection Model Requirements

Status: approved. All questions (1 to 15) are answered; changes from the design
review (2026-12-06) are applied: cancel is `F9` (`Ctrl+C` stays copy), and the
Monitoring connection also serves the Administration live refresh. See
`design.md` and `tasks.md` in this folder.

## Goal

Today one MySQL connection serves the whole application (ADR-0002). The SQL
Workspace runs the user's statements on it, and every other screen (Object
Browser, Administration, Monitoring, autocomplete) queries the same session.
This has four problems:

- **A long statement blocks the tool.** While an `ALTER` or a long `SELECT`
  runs in the SQL Workspace, every other screen shows "Connection busy". A DBA
  cannot watch the server (or the running statement) while it runs, which is
  exactly when it matters.
- **Tool queries run inside the user's session.** After the user types
  `BEGIN`, `SET SESSION ...`, or `USE x`, the tool's metadata and monitoring
  queries run inside that transaction and with those settings, and the Process
  List cannot tell the user's session apart from the tool's.
- **One failure takes everything down.** Killing the user's statement, or a
  dropped connection, stops Monitoring and the Object Browser too.
- **Monitoring has gaps.** It can only sample while its screen is shown, so
  graphs are empty after working elsewhere.

The fix is three connections to the same server, each with one job and one
thread. The part of ADR-0002 that matters (one server per process, no ambiguity
about which server you are on) stays.

## Background (verified 2026-11-29)

- Concurrent use of one connection crashes the MySQL C driver (segfault). The
  current guard (`connection/guard.py`, error-handling-polish task 12a) prevents
  it by making the UI thread report "Connection busy". The guard stays on every
  connection as a safety net; in normal use it should no longer trigger.
- Textual keeps timers (and installed screens) alive after the user leaves a
  screen; live timers check `_can_poll()`.
- The MySQL driver keeps the password in plain text inside each open connection
  for its own `reconnect()` (`mysql/connector/abstracts.py`,
  `self._password = password`).
- In the SQL editor (a Textual `TextArea`), `Ctrl+C` copies the selection. At
  app level Textual binds `Ctrl+C` to a hidden "press Ctrl+Q to quit" hint.

## Terminology

| Connection | `program_name` | Used by | Thread |
|---|---|---|---|
| **SQL Workspace connection** | `mydba [sql workspace]` | User statements in the SQL Workspace (execute, EXPLAIN, export) | SQL Workspace worker thread |
| **UI connection** | `mydba [tui]` | Object Browser, Administration, server detection, Workspace autocomplete, kill and cancel actions | UI thread |
| **Monitoring connection** | `mydba [monitoring]` | The background connection: Monitoring sampling and all Administration data loading (first load, `R`, live refresh) | Monitoring sampler thread and short-lived Administration refresh workers, serialized by the connection guard |

- **The user's session** is the SQL Workspace connection.
- **Session ID:** the MySQL connection ID (`CONNECTION_ID()`), as shown in the
  Process List `Id` column.
- **Single-connection mode:** the fallback where every module shares the SQL
  Workspace connection behind the guard (today's behavior).

## User Stories and Acceptance Criteria

### 1. Three connections to one server

As a DBA, I want my SQL session separate from the tool's own queries, so that
neither gets in the way of the other.

- WHEN a profile connects THEN the system SHALL open the SQL Workspace, UI, and
  Monitoring connections at connect time, to the same server, user, and profile
  settings (SSL, SSH tunnel, option files, login path). (Q5)
- The system SHALL NOT connect to more than one server per process (ADR-0002's
  one-server rule stays).
- Each connection SHALL be used only by the module and thread listed in the
  Terminology table. Workspace autocomplete SHALL use the UI connection.
- WHEN the profile uses an SSH tunnel THEN all connections SHALL go through the
  same tunnel.
- WHEN the profile has an init command THEN the system SHALL run it on every
  connection. (Q4)

### 2. Use the tool while a statement runs

As a DBA, I want to run a long statement and examine the server at the same
time, so that I can watch its progress and its effect.

- WHILE a statement runs in the SQL Workspace THEN the Object Browser,
  Administration, and Monitoring SHALL work normally (no "Connection busy").
- WHILE a statement runs THEN the user SHALL be able to leave the SQL Workspace
  and come back; the statement SHALL keep running, and its results (or error)
  SHALL be shown in the Workspace when it finishes.
- WHEN a statement finishes while the user is on another screen THEN the
  system SHALL show a short notification (statement finished or failed).
- UI queries SHALL NOT wait behind the user's locks for long. On the UI and
  Monitoring connections only, the system SHALL set fixed limits after the init
  command: `lock_wait_timeout = 5`, `innodb_lock_wait_timeout = 5`, and
  `max_execution_time = 10000` (10 s, `SELECT` only). (Q3) WHEN a UI query hits
  a limit THEN it SHALL fail with the shared error format instead of freezing
  the interface.

### 3. The tool never touches the user's session

As a DBA, I want my transaction and session settings to be mine only.

- The UI and Monitoring connections SHALL NOT run inside a transaction the user
  opened, and SHALL NOT be affected by `SET SESSION`, `USE`, or user variables
  run in the SQL Workspace.
- Apart from the existing confirmed actions (`KILL`, `KILL QUERY`), the UI and
  Monitoring connections SHALL NOT change server or session state that affects
  the user's work.
- Workspace autocomplete SHALL use the SQL Workspace session's current database
  (the database selected with `USE` or the profile default), even though the
  lookups run on the UI connection.

### 4. Monitoring samples in the background

As a DBA, I want Monitoring graphs already filled when I come back to them, so
that I can see what happened while I was working elsewhere.

- The Monitoring dashboard SHALL sample on the Monitoring connection, on its own
  thread, independent of which screen is shown.
- Sampling SHALL start the first time the user opens Monitoring (Q15) and then
  run all the time, on by default, whichever screen is shown, until the
  connection is closed, so graphs are ready and keep their full 30-minute
  history when the user returns.
- `L` on the Monitoring screen SHALL pause and resume background sampling (a
  pause SHALL survive leaving the screen); `R` SHALL sample now; `I` SHALL
  change the interval, as today.
- The sampling load SHALL stay as documented in `docs/10-monitoring.md` (one
  cheap status snapshot per tick, plus the Replication sub-tab's reads).
- All Administration data loading (a tab's first load, manual `R`, and live
  refresh) SHALL run on a worker thread over the Monitoring connection, so it
  never blocks the interface, and live refresh SHALL keep refreshing only while
  the tab is visible. Detail views and `KILL` actions SHALL stay on the UI
  connection. WHEN the Monitoring connection is not available THEN loading SHALL
  run on the UI connection as today.
- WHEN the Monitoring connection is not available (refused, or auto-reconnect
  gave up) THEN Monitoring SHALL sample on the UI connection only while its
  screen is shown (today's behavior), and SHALL say so on the screen.

### 5. My connections are easy to recognize

As a DBA, I want to see which sessions are mine, so that I never confuse them
with application sessions or kill the wrong one.

- Each connection SHALL report the `program_name` in the Terminology table.
- The SQL Workspace SHALL show its current session ID (for example in its
  status bar), and SHALL update it after a reconnect.
- The Process List SHALL mark the tool's own sessions so they stand out, with a
  marker that does not depend on color alone, and SHALL distinguish them: for
  example, in a separate icon column (so the IDs stay aligned): an orange `▶` for
  the SQL Workspace session, an orange `◆` for the UI and Monitoring sessions, and
  a gray `●` for all other sessions, with a legend in the info line. (Q10; revised
  2026-12-06)
- The Process List detail view SHALL say which of the tool's sessions a row is
  ("your SQL Workspace session", "mydba UI session", "mydba Monitoring
  session").
- The same marking SHALL appear in Transactions, InnoDB Locks, and Metadata
  Locks (waiting and blocking sessions). (Q6)

### 6. Cancel and kill rules

As a DBA, I want to stop my own long statement, but never kill the tool by
accident.

- The system SHALL refuse to kill the UI and Monitoring connections.
- The system SHALL allow `KILL QUERY` on the SQL Workspace session from the
  Process List and the other tabs with kill actions, with a confirmation that
  says it is the user's own SQL Workspace session. This cancels the running
  statement.
- The system SHALL allow `KILL` on the SQL Workspace session with a strong
  confirmation that states it ends the SQL session (open transaction rolled
  back, session settings and temporary tables lost). (Q7)
- WHILE a statement runs in the SQL Workspace THEN `F9` SHALL cancel it without
  confirmation, by sending `KILL QUERY <workspace session id>` on the UI
  connection (Q8, Q12; `Ctrl+C` keeps copying the selection in the editor and
  is not used for cancel). The result panel SHALL show that the statement was
  cancelled.

### 7. Lost connections and reconnect

As a DBA, I want a dropped connection to affect only what it serves, and the
tool to recover by itself where that is safe.

- **SQL Workspace connection:** reconnects only when the user asks (Q9). WHEN
  it is lost THEN the SQL Workspace SHALL show the error with the reconnect
  hint, and the rest of the tool SHALL keep working. A reconnect SHALL keep the
  editor and session log (same endpoint), as today, and SHALL tell the user that
  server session state (transaction, session variables, temporary tables) was
  reset. While a statement is running, reconnecting SHALL be refused, as today.
- **UI and Monitoring connections:** reconnect automatically (Q9). WHEN one is
  lost THEN the system SHALL retry in the background (attempts and waits in
  Q13), without blocking the interface, and SHALL show the retry state on the
  affected screens (for example "UI connection lost, reconnecting (3/10)").
  - Retrying SHALL stop at once on errors that a retry cannot fix (for example
    access denied, account locked, password expired), and report them.
  - WHEN retries succeed THEN the visible screen SHALL reload.
  - WHEN retries give up and the SQL Workspace connection is alive THEN the
    system SHALL switch to single-connection mode (story 8) with a clear
    notification. For the Monitoring connection, Monitoring falls back to the
    UI connection as in story 4.
  - WHEN retries give up and the SQL Workspace connection is also lost THEN the
    system SHALL report that the server is unreachable and wait for the user's
    manual reconnect, which rebuilds all connections.
- The status bar SHALL say which connection is lost or reconnecting.
- **Manual reconnect** (`Ctrl+Shift+X` in the SQL Workspace, `X` on the other
  screens) is about the user's main session: it SHALL drop all three
  connections and open three new ones, giving the user a fresh SQL session, and
  SHALL tell the user that server session state was reset. The UI and
  Monitoring connections SHALL NOT need manual intervention in normal
  operation. `X` outside the SQL Workspace SHALL ask for confirmation while the
  SQL Workspace connection is alive (it ends the user's session).
- Manual reconnect SHALL work for profiles whose password was typed at the
  prompt (story 9).

### 8. Single-connection mode

As a DBA on a locked-down server, I want the tool to still work.

- WHEN the UI connection cannot be opened at connect time (for example errno
  1203 `max_user_connections` or 1040 `max_connections`), or auto-reconnect
  gives up THEN the system SHALL run every module on the SQL Workspace
  connection behind the guard (today's behavior), and SHALL mark it clearly
  (for example "single-connection mode" in the status bar). (Q2)
- WHEN only the Monitoring connection cannot be opened THEN only Monitoring
  SHALL fall back (story 4); the tool stays in two-connection mode.
- Switching modes SHALL NOT crash or leave a half-open connection.
- (Whether the tool tries to leave single-connection mode later is Q15.)

### 9. Passwords in memory

As a DBA who types the password at the prompt, I want reconnects to work
without the password being easy to read from memory.

- The system SHALL keep a password typed at the prompt in process memory for
  the life of the process, to open the connections at connect time and for
  reconnects. (Q1)
- It SHALL NOT be stored as plain text by the tool: the tool's copy SHALL be
  obfuscated with a random key generated per process, held as bytes, and
  decoded only at the moment of connecting. (See Q1 review note: hashing is not
  possible.)
- It SHALL never be written to disk or to any log.
- `docs/12-security.md` SHALL state the limits honestly: the obfuscation keeps
  the password out of a simple strings or grep scan of a memory dump, but not
  from someone analyzing the dump; the MySQL driver itself keeps a plain-text
  copy inside each open connection. `.mylogin.cnf` remains the recommended way
  to avoid typing passwords.

### 10. Transparency and logging

- All connections SHALL write every statement to the SQL log, as today. The SQL
  log source SHALL make the connection clear (for example `workspace...`,
  `monitoring...`, `browser...`, `administration...`).
- The application log SHALL record connect, disconnect, reconnect attempts and
  results, connection lost, and mode switches per connection, with the session
  ID and `program_name`, never credentials.

### 11. Compatibility

- First-class targets per MDBA-0024 (MySQL 8.0, 8.4, 9.7+, Percona, Aurora).
- Aurora: all connections SHALL go to the same endpoint the profile names
  (writer or reader), ADR-0006.
- Best-effort servers SHALL degrade the same way (stories 4 and 8).

### 12. Documentation, ADR, and tests

- A new ADR (ADR-0008) SHALL record the change: one server per process, three
  connections (SQL Workspace, UI, Monitoring) with one thread each, automatic
  reconnect for the UI and Monitoring connections, and single-connection mode as
  the fallback. It supersedes ADR-0002's single-connection rule; ADR-0002 itself
  is not edited except for a "Superseded in part by ADR-0008" status line.
- Update `docs/02-architecture.md` (Connection Model, Connection Use and
  Threads), `docs/04-navigation.md` (Multiple Sessions, Reconnect, the `F9` cancel key),
  `docs/05-connection-manager.md`, `docs/07-administration.md` (Process List
  marking, kill rules), `docs/08-sql-workspace.md` (session ID, `F9` cancel, leaving
  the Workspace during a run), `docs/10-monitoring.md` (background sampling),
  `docs/12-security.md` (password handling, Multiple Sessions),
  `docs/17-decision-log.md`, `README.md`, `ROADMAP.md`, `CHANGELOG.md`,
  `docs/21-project-status.md` (backlog item `monitoring-background-sampling`
  and Open Question 3 are covered by this spec).
- Tests for: connection setup and each fallback, per-connection program names
  and limits, routing (which module uses which connection), autocomplete
  current database, background sampling and its pause, Process List and other
  tabs' marking, kill and cancel rules (including `F9`, and `Ctrl+C` still copying with and
  without a selection), auto-reconnect (retry, stop on access errors, give up and fall
  back), manual reconnect, and password obfuscation (no plain-text copy kept by
  the tool).

## Out of Scope

- Connecting to more than one server per process (ADR-0002 stays).
- Multiple SQL Workspace sessions or editor tabs with separate sessions.
- Connection pooling.
- Automatic reconnect of the SQL Workspace connection (it carries the user's
  session state).
- Background refresh of the Administration live tabs.

## Open Questions

### Answered (2026-11-29)

1. **Prompted passwords.** Keep in memory for the life of the process.
   Answer: OK, but can we keep it in some hashed form in memory, not in
   plaintext, so if somebody dumps the memory it is not exposed?
   Review note: hashing is not possible, because logging in needs the real
   password (`caching_sha2_password` sends it on the first connect), and a hash
   cannot be turned back. Proposed instead: obfuscated in memory (random
   per-process key, bytes, decoded only when connecting), with the limits
   documented (story 9). Confirm in Q14.
2. **Fallback when a second connection is refused.**
   Answer: Single-connection mode.
3. **Tool session limits.** Fixed values or settings?
   Answer: Fixed for now.
4. **Init command on the tool connection.**
   Answer: Both. (Now: all three connections; the tool limits from story 2 are
   applied after it, so they always win.)
5. **When to open the Workspace connection.**
   Answer: At connect time. (Now: all three connections.)
6. **Marking beyond the Process List.**
   Answer: Yes.
7. **`KILL` on the Workspace session.**
   Answer: As recommended (allowed with a strong confirmation).
8. **Cancel key in the SQL Workspace.**
   Answer: Yes, `Ctrl+C` if possible?
   Review note: possible. `Ctrl+C` copies the selection in the editor today, so
   proposed: while a statement runs and the editor has no selection, `Ctrl+C`
   cancels; with a selection, or when nothing runs, it copies as today. Matches
   the `mysql` client (MDBA-0023, familiarity). Confirm in Q12.
9. **Reconnect scope.**
   Answer: We should have reconnect only for the SQL Workspace connection. The
   other one should reconnect automatically on failure. Try a few times (for
   example 10 times) and if not possible then report an error and fall back to
   single-connection mode with a clear notification.
   Review note: agreed and applied to the UI and Monitoring connections (story
   7). Refinements: retries stop at once on access errors; the fallback applies
   only while the SQL Workspace connection is alive (if the server is down,
   everything is down, and the manual reconnect rebuilds all). Retry timing is
   Q13; the manual reconnect keys are Q11.
10. **Process List marker style.**
    Answer: Good enough.

### Follow-up questions

11. **Manual reconnect keys.** Proposed: one manual reconnect action that
    reconnects the SQL Workspace connection and restarts any UI or Monitoring
    connection that is down, available as `Ctrl+Shift+X` in the SQL Workspace
    and `X` on the other screens (so you do not have to go to the Workspace
    first). Alternative: `Ctrl+Shift+X` in the SQL Workspace only, and remove
    `X` from the other screens. Recommended: the first.
    Answer: ok
    Revised (design review R2, 2026-12-06): one action, always rebuilds all
    three connections (see story 7); no partial restart of the tool connections.
12. **`Ctrl+C` behavior.** Confirm: cancel while a statement runs and nothing
    is selected; copy otherwise. Recommended: yes.
    Answer: no, that can be confusing. If we stick with Ctrl+C for copy then we should use another one for Kill, example Ctrl+Shift+C (check if it is available)
    Result (design review R1, 2026-12-06): `Ctrl+Shift+C` is not reliable
    (many terminals never deliver it), so cancel is `F9` only.
13. **Auto-reconnect timing.** Proposed: 10 attempts, waiting 1, 2, 4, 8, then
    15 s between attempts (about 2 minutes in total), on a background thread.
    Recommended: as proposed.
    Answer: ok
14. **Password obfuscation.** Confirm the approach in story 9 (obfuscated, not
    hashed, limits documented). Recommended: yes.
    Answer: yes
15. **Background sampling start and leaving single-connection mode.**
    (a) When does Monitoring start sampling in the background: when the user
    first opens Monitoring (recommended: no extra load for users who never use
    it), or at connect time? (b) After falling back to single-connection mode,
    should the tool try to open the UI connection again later (for example on
    the next manual reconnect, recommended), or stay in that mode until restart?
    Answer: as recommended
    Review answer R3 (2026-12-06): Monitoring keeps sampling in the background
    after the first open, live on by default; the Monitoring connection also
    serves the Administration live refresh.

## Notes for the Design (from the 2026-11-29 investigation)

Facts and code pointers so the design does not start from zero. Verify each
before relying on it.

- **Connection setup:** `connection/connector.py`, `connect()` and
  `_build_connect_kwargs()`. `program_name` is set in `kwargs["conn_attrs"]`
  (today `mydba` for the single connection). The init command runs once on the
  new connection inside `connect()`.
- **Guard:** `ConnectionResult` wraps its connection with
  `connection/guard.py`. Each connection keeps its own guard. The SQL Workspace
  holds the guard per batch (`workspace.py`, `_execute_in_thread`,
  `_direct_export_thread`). The guard's "UI thread never waits" rule assumes the
  main thread; the Monitoring sampler thread waits like any worker.
- **App state:** `MyDBAApp.db_connection`, `server_info`, `connection_status`,
  `connection_lost`, `mark_connection_lost()`, `apply_connection()`,
  `reconnect()`, `_reconnect_worker()` in `app.py`. Profile connect runs in
  `ProfilesScreen._connect_worker()` and CLI connect in `_cli_do_connect()`.
  Every module reads `app.db_connection` today; routing needs one accessor per
  role.
- **Passwords:** reconnect uses only `profile.password`
  (`app.py`, `_reconnect_worker`), so it probably fails today for
  prompted-password profiles (read in the code, not tested). Existing
  `utils/obfuscate.py` is a machine-keyed XOR for stored passwords; the
  in-memory obfuscation should use a random per-process key instead.
- **Own-session checks:** four kill paths in `ui/screens/administration.py`
  compare against `app.server_info.connection_id` (from `server/detection.py`,
  `SELECT CURRENT_USER(), DATABASE(), CONNECTION_ID()`). They need all three
  session IDs and the new kill rules.
- **Process List data:** the Program column comes from
  `performance_schema.session_connect_attrs` (`program_name`) on the MySQL 8.0+
  path; marking should use the session IDs the app knows, which also works when
  `session_connect_attrs` is unavailable.
- **Autocomplete:** `workspace.py`, `_get_autocomplete_cache()` and
  `_get_schema_objects_for()`, run on the UI thread and use `SELECT DATABASE()`
  of whatever session they run on. After the split, the SQL Workspace's current
  database must come from the SQL Workspace session (for example read with
  `SELECT DATABASE()` on that connection at the end of each batch, while the
  worker still holds it).
- **Status bar:** built by `build_connection_status()` in `profiles.py`; the
  Workspace's `_sync_status_bar()` shows `app.connection_status`. The session ID
  and mode/retry states need their own parts.
- **SSH tunnel:** `connection/tunnel.py` is a paramiko forwarder; its accept
  loop opens one SSH channel per accepted local socket (`listen(5)`), so three
  MySQL connections should work through one tunnel. Read in the code, not
  tested.
- **Leaving the Workspace mid-run:** `WorkspaceScreen` is a named, installed
  screen (`app.py` `SCREENS`), and Textual keeps installed screens and their
  timers alive when hidden (verified for timers). The worker is expected to keep
  running and post results on return; not yet verified for workers.
- **Monitoring today:** `ui/screens/monitoring.py`. `MonitoringScreen` owns one
  timer and calls `_sample_all()` on the UI thread; each `MonitoringSubView`
  keeps its own rolling series (`_series`, `_prev`, `_last`) and calls
  `fetch_snapshot()` (`services/monitoring.py`), and the Replication sub-view
  calls `fetch_replication()`. Background sampling needs the series moved out
  of the widgets into a sampler service that the screen reads from, with
  results handed to the UI thread (for example `call_from_thread`).
- **Cancel key:** `F9` is free (`F5` to `F8`, `F10` are used). **Ctrl+C:** `TextArea` binds `ctrl+c,super+c` to copy
  (`textual/widgets/_text_area.py`); `App` binds `ctrl+c` to `help_quit`
  (system, hidden). The SQL editor is `_CompletingTextArea` in
  `ui/widgets/sql_editor.py`, which already intercepts keys.
- **Polling rules:** `_can_poll()` in `ui/screens/administration.py` checks the
  app's single connection for busy; it should check only the UI connection.
- **Error classifier:** `services/errors.py` already separates access and
  login errors (1044, 1045, 1698, 3118, 1820) from connection-lost errors, which
  the auto-reconnect needs for "stop at once" decisions.
