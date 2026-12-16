# Workspace Exit Speed Requirements

Status: Draft, 2026-12-06 (waiting for review)

## Goal

Going back to the Object Browser (from the SQL Workspace, Administration,
Monitoring, or the profiles screen) must not freeze the interface. Opening
Administration must not load tabs the user has not opened. Both problems come
from doing network work on the UI thread, or doing it when it is not needed.
They are small on a local server and large over a slow link.

This spec follows `app-logging`. Its findings (`app-logging/tasks.md`, Findings,
and the analysis of the Aurora run over an SSH tunnel) are the evidence.

## Evidence (read from `app.log` and `sql.log`, not guessed)

Local server (run `898b6e`, about 3 ms per statement):

- Every return to `main_workspace` ("Screen shown ... via=pop") took 321 to 388
  ms, with a UI stall of 363 to 482 ms.

Aurora Reader over an SSH tunnel (run `a42176`, about 330 ms per statement):

- The same return took 3 208 to 3 370 ms, and the UI stalled for 3 274 to 3 400
  ms (5 715 ms the first time after connecting). Keys and redraw did nothing for
  that time.
- The stall stack is always the same: `MainWorkspaceScreen.on_screen_resume`,
  then `_build_dependency_graph()`, then `build_dependency_graph(connection)` on
  the UI thread.
- `sql.log` shows what runs on each return: one `browser.schemas` query, then 8
  `dependencies.enum.*` queries (tables, views, procedures, functions,
  triggers, events, foreign keys), one after another on the UI connection.
  About 9 statements, about 3 seconds at 330 ms each.
- Connecting also stalls the UI: `apply_connection` runs server detection on the
  UI thread, 7 statements in a row (`server.detection@ui`), about 2.3 s; the UI
  was frozen for 5.7 s after the connect (stall `total_ms=5715`).
- Opening Administration started a load for every tab at once (15 loads: process
  list, connections, transactions, locks, metadata locks, users, variables,
  status, and all 8 Performance sub-tabs). They run in sequence on the one
  Monitoring connection, about 330 to 430 ms each, so about 5.5 seconds of
  queries for tabs nobody opened.

## Principles

- **No network work on the UI thread.** A query may run on a worker thread, or
  not at all. (Existing rule from `connection-model`, ADR-0008; the Object
  Browser is the part that still breaks it.)
- **Do work only when something changed.** Navigating between screens does not
  change the schema, so it must not rebuild the dependency graph.
- **Respect the shared-connection rules.** Any new worker uses a guard-protected
  connection and never overlaps another user of it (see the connection
  threading rules). No new timer or thread may use the shared connection
  without holding its guard.
- **Measure with the new log.** Every change here is checked against `app.log`
  (`UI stall`, `Screen shown ... elapsed_ms`, `load ...`).

## User Stories and Acceptance Criteria

### 1. Returning to the Object Browser is instant

As a DBA, I want to leave the SQL Workspace (or any screen) and see the Object
Browser at once, so that the tool feels fast on any link.

- WHEN the Object Browser is shown again (resume) THEN the system SHALL NOT run
  any query on the UI thread.
- WHEN the Object Browser is shown again THEN the system SHALL show the tree and
  the content it already has, without a visible reset, and `app.log` SHALL show
  no `UI stall` caused by it, whatever the latency of the connection.
- WHEN the schema list is refreshed on resume THEN it SHALL run on a worker
  thread and update the tree when it arrives. The tree stays usable meanwhile.
  (Open question 1: whether to refresh on every resume or only after a change.)

### 1b. Connecting does not freeze the UI

- WHEN connections are adopted after a connect or reconnect THEN server
  detection (`detect()`) SHALL run on the worker thread that opened the
  connections (or another worker), and `apply_connection` SHALL receive the
  finished `ServerInfo`. The UI thread SHALL NOT send a query.
- The status bar SHALL show "connecting" until detection is done, then the full
  text, as it does today.

### 2. The dependency graph is built once, off the UI thread

As a DBA, I want the dependency graph without paying for it on every screen
change.

- The system SHALL build the dependency graph on a worker thread, over the UI
  connection's guard (or the Monitoring connection; the design decides), never
  on the UI thread.
- The system SHALL NOT rebuild the graph on a screen resume. It SHALL rebuild
  it when: the connection or profile changes (connect, reconnect, endpoint
  switch), the user asks for a refresh (`R`, existing), or the first time it is
  needed.
- WHEN the graph is not ready yet and the user opens a view that needs it THEN
  the view SHALL say it is loading, and fill in when ready. It SHALL NOT block.
- WHEN a build fails THEN the error SHALL be shown as today (error classifier)
  and the rest of the Object Browser SHALL keep working.
- WHEN the graph is built THEN `app.log` SHALL have a `load` line with source
  `browser.dependency_graph`, role, duration, and counts (not names), so its
  cost is visible (gap noted in `app-logging` Findings).
- The existing "Building dependency graph..." message SHALL be shown only while
  a build really runs.

### 3. Administration loads only what is shown

As a DBA, I want Administration to open fast, because I only look at one tab at
a time.

- WHEN the Administration screen opens THEN the system SHALL start the load for
  the active tab only (and, inside Performance, only the active sub-tab).
- WHEN a tab is shown for the first time THEN the system SHALL load it then.
  WHEN it is shown again THEN existing behavior stays (respects each view's own
  refresh policy; live views keep their timers).
- WHEN many loads are queued on the Monitoring connection THEN a load for a tab
  that is no longer shown SHALL NOT delay the one the user is waiting for.
  (Design decides how: skip, cancel before start, or queue by priority.)
- Behavior of live updates, filters, sorting, and detail dialogs SHALL NOT
  change.

### 4. Evidence stays in the log

- After this spec, a run over a slow link SHALL show in `app.log`: no `UI stall`
  on screen changes, `Screen shown ... via=pop name=main_workspace` under 250 ms
  at 330 ms latency, and the Administration open producing one load line, not
  fifteen.
- A test SHALL show the same with a fake connection that sleeps per statement,
  so the rule is checked without a real remote server.

## Out of Scope

- Reducing the number of statements per load (combined queries, parallel
  connect, removing extra round trips). That is `remote-connection-speed`.
- Changing what the dependency graph contains, or its parser.
- Caching graph data across runs (on disk).
- A progress bar or spinner design beyond a "loading" text.

## Relation to `ui-thread-free`

This spec fixes the measured freezes (screen return, connect, Administration
open). `ui-thread-free` (next) makes the rule general: the UI thread never runs
a query, for every screen, with a shared loading-state mechanism and a detector.
The loader this spec introduces for the graph and schema list is kept small so
that spec can reuse it.

## Open Questions

(None. Answered 2026-12-06, see Decisions.)

## Decisions

| Date | Decision |
|---|---|
| 2026-12-06 | The schema list refreshes in the background on every resume; the tree stays usable meanwhile. |
| 2026-12-06 | The dependency graph is built on a worker thread over the UI connection, with its guard. |
| 2026-12-06 | The graph is built at connect, in the background, so it is usually ready. |
| 2026-12-06 | Server detection at connect moves off the UI thread (story 1b), found in the Aurora run. |
