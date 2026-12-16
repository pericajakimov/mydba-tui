# UI Thread Free Requirements

Status: Approved, 2026-12-06 (open questions answered as proposed). Follows `workspace-exit-speed`.

## Goal

The thread that draws the screen and reads the keyboard (the UI thread) never
talks to the database. Queries run on background threads, the results are
prepared there, and the UI shows them when they are ready. Where data is not
ready, the screen says so ("Loading ...", or "Not available yet") and stays
usable. The slowness of a link, a VPN, or a busy server then shows up as data
that arrives later, never as a frozen interface.

A DBA expects slow queries on a slow link. A DBA does not expect keys and
redraw to stop working because of it.

## Where we are

`connection-model` (ADR-0008) already did this for Administration data loads and
Monitoring sampling: they run on worker threads over the Monitoring connection
and hand the result to the UI thread. The measured runs (`app.log`, local and
Aurora over an SSH tunnel) show what is left on the UI thread:

- Server detection at connect (7 statements), the Object Browser tree, schema
  list, table, view, routine, trigger, and event metadata tabs, DDL, sample
  data, and the dependency graph (`ui/screens/main_workspace.py`,
  `app.py`, `server/detection.py`).
- Administration detail dialogs and kills (`administration.py`, by design on the
  UI connection, but still called on the UI thread).
- SQL Workspace: the extra `SELECT DATABASE()` after a run, autocomplete reads.

`workspace-exit-speed` fixes the three freezes that were measured. This spec
removes the rest and keeps it that way.

## Principles

- **One rule: the UI thread sends no query.** Not even a fast one. A statement
  that takes 3 ms locally takes 330 ms through a tunnel.
- **One worker per connection, not one for everything.** Each of the three
  connections (ADR-0008) already has a single user at a time, enforced by its
  guard. Their work runs on separate threads, so a slow Monitoring load never
  delays the Object Browser, and a long statement in the SQL Workspace delays
  nothing else. A single shared query thread would queue everything behind the
  slowest statement.
- **The UI never waits.** It asks for data, shows what it has, and is told when
  new data is ready. It never blocks on a thread, a lock, or a queue.
- **Each screen shows the state of its data**: loading, ready, empty, unavailable
  (not permitted), or error. The existing error classifier and "unavailable vs
  empty" rule stay.
- **Shared-connection rules stay** (the guard, no overlapping use, no widget
  touched from a worker). The workers call `call_from_thread` to hand over
  results, as today.
- **Measured, not assumed.** A detector in `app.log` reports any query that
  runs on the UI thread, so the rule is checked on every run, not only in
  review.

## User Stories and Acceptance Criteria

### 1. The UI thread never queries

As a DBA on a slow link, I want the tool to react to every key at once.

- WHEN any screen loads or refreshes data THEN no statement SHALL be sent from
  the UI thread, on any server or link speed.
- WHEN a statement is sent from the UI thread (a mistake in new or old code)
  THEN the system SHALL write a `WARNING` to `app.log` with the source name, the
  duration, and the screen, with no SQL text. At `DEBUG` it SHALL add the call
  stack. (This is a new check in the SQL logging layer: it knows the calling
  thread.)
- A test SHALL run the main flows (connect, open each screen and tab, expand the
  tree, select each object type, run a statement, kill, export) against a fake
  connection that records the thread of each call, and fail if any call came
  from the UI thread.

### 2. A shared way to load data and show its state

- The system SHALL provide one small mechanism for "load this on a worker, then
  hand it to the UI": it runs the fetch on the right connection's worker under
  its guard, times it (`timed`), classifies errors, and delivers
  `loading`, `ready`, `empty`, `unavailable`, or `error` to the screen.
- Screens SHALL use it instead of calling services directly. Administration's
  `_start_load` and the loader from `workspace-exit-speed` are the starting
  points; the design decides whether to extend them or replace them.
- WHEN a result is ready but the screen has changed (the user went away or chose
  another object) THEN the result SHALL be dropped or stored without touching
  widgets that no longer exist, and SHALL NOT overwrite newer data (a later
  request wins).
- WHEN the user asks for another object while one is loading THEN the old load
  SHALL not delay the new one more than the connection's own queue requires; an
  old request that has not started SHALL be skipped.

### 3. Every screen shows a clear loading and unavailable state

- Grids, graphs, tabs, and detail panels SHALL show "Loading ..." while the
  first data is on its way, and "Data not available yet" or the specific
  unavailable message otherwise, never an empty grid that looks like "no rows".
  (The "empty vs unavailable" rule in `docs/16-coding-standards.md` applies.)
- WHEN data is refreshed in the background THEN the old data SHALL stay visible
  until the new data arrives (no flicker to empty).

### 4. The Object Browser

- Expanding a node, selecting an object, and opening a metadata tab SHALL load on
  a worker and fill in when ready. Navigation keys SHALL keep working while a
  load is running, including selecting another node.
- DDL, sample data, grants, partitions, and the dependency views SHALL follow the
  same rule.

### 5. Administration details, kills, and the SQL Workspace

- Detail dialogs (session, transaction, lock, user grants, statement) SHALL open
  at once with "Loading ..." and fill in when the load is done.
- Kill SHALL send its statement from a worker and report the result when done.
- The SQL Workspace SHALL NOT send statements on the UI thread: reading the
  current database, autocomplete metadata, and any other helper statement run on
  a worker. (Reducing how many statements it sends is `remote-connection-speed`.)

### 6. Behavior over a slow link is testable

- A test double SHALL add a configurable delay per statement (for example 330
  ms), so tests and manual runs can reproduce a slow link without a remote
  server. A run with 330 ms per statement SHALL show no `UI stall` in
  `app.log` for any of the flows in story 1.

### 7. Documentation

- `docs/02-architecture.md` and `docs/16-coding-standards.md` SHALL state the
  rule and how to load data (the shared mechanism), and `docs/09-rendering.md`
  the loading and unavailable states. An ADR (MDBA-0029) records the rule.

## Out of Scope

- Reducing the number of statements per action (`remote-connection-speed`).
- Moving rendering to another thread. Textual draws on its own event loop; only
  database work moves.
- Changing the three-connection model (ADR-0008).
- Background prefetching of data the user has not asked for, beyond the
  dependency graph and the schema list (decided in `workspace-exit-speed`).

## Honest limits (for the design to handle)

- Python has one interpreter lock. Waiting on the network releases it, so slow
  links are not a problem. CPU-heavy work in a worker, such as parsing every
  view definition for the dependency graph (0.4 s locally), still competes with
  the UI thread for the interpreter. It will not freeze the UI as before, but
  can make it a little less smooth. The design should measure it, and if
  needed split the work into small chunks or reduce the parsing.
- Some actions are naturally "blocking" for the user (a button that exports a
  result). They still run on a worker; the screen shows progress and stays
  responsive, but the user waits for the result.

## Open Questions

(None. Answered 2026-12-06, see Decisions.)

## Decisions

| Date | Decision |
|---|---|
| 2026-12-06 | A query on the UI thread is a `WARNING` in `app.log` at run time (source, duration, screen; the stack at `DEBUG`), and a failing test. |
| 2026-12-06 | Loader shape: extend the existing `BackgroundLoad` (from `workspace-exit-speed`) rather than a second mechanism; `_start_load` for Administration views stays as it is unless the design finds a reason to merge. |
| 2026-12-06 | Migration order: detector first (it lists everything), then connect and retire, the Object Browser, Administration details and kills, the SQL Workspace helpers and the Monitoring fallback. |
| 2026-12-06 | Found in the Aurora run after `workspace-exit-speed`, to fix here: expanding a tree node, opening an object (9 statements), SQL Workspace autocomplete, Administration detail dialogs, and the sampler stop and connection close on disconnect and reconnect. |
