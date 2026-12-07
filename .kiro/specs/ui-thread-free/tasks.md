# UI Thread Free Tasks

Status: Done, 2026-12-07

Spec: `requirements.md` (stories 1 to 7), `design.md`.

Execution plan: Kiro implements tasks 1 to 9 in one run, ticking each box as it
finishes, then runs `make format lint typecheck test`. You then run `make all`
and try the app locally and on Aurora (task 10, `--log-level debug`). After you
confirm, Kiro does task 11 (docs) and proposes one commit message in the format
of `.kiro/steering/workflow.md`. If task 4, 5, or 6 turns out larger than
expected, Kiro stops at that boundary and reports.

Use the Makefile for everything: `make lint`, `make typecheck`, `make test`.

Rules for every task (project memory and `design.md`):

- A worker never touches a widget; results reach the UI thread only through
  `app.call_from_thread` (inside `BackgroundLoad`).
- Every use of a connection holds its guard. No new timer or thread uses a
  shared connection without it. The UI thread never waits on a guard.
- No SQL text, row data, or password reaches `app.log`.
- Do not add private attributes with names Textual uses (`_running`, `_loading`
  on screens, and so on); grep Textual first and cover new state with a test that
  mounts the real screen.
- Behavior the user sees stays the same except "Loading ..." first, then the
  data. Rendering code is kept; only the query half moves.
- One screen per task; run `make test` after each.

- [x] 1. The detector and the test fixture (design section 1, story 1)
  - `log_sql` reports a statement sent on the main thread: `WARNING` on
    `mydba.ui` (`Query on UI thread: source=... ms=... screen=...`, stack at
    `DEBUG`), no SQL text; a module-level `ui_thread_query_hook` list for tests.
  - Fixture `ui_thread_queries` in `tests/conftest.py`.
  - Done when: `ruff` and `mypy` pass.
  - Test: `tests/logging/test_ui_thread_detector.py`: main thread writes the
    warning and calls the hook, a worker thread does not, no SQL in the line, the
    screen name is present.

- [x] 2. `BackgroundLoad`: keys, UI connection, cancel points, role (design section 2)
  - `key` (latest wins per key, `cancel(key)`), `use="ui"` (the UI connection),
    `checkpoint()` and `LoadCancelled` (thread-local; no `on_fail` on cancel;
    `DEBUG` line `Load cancelled`), `role` property, `LOADING` and `loading(what)`
    text helpers, "waiting for the SQL Workspace statement" text when the guard is
    busy at start.
  - Done when: existing `BackgroundLoad` tests still pass.
  - Test: extend `tests/ui/test_background_load.py`: two keys both deliver, one
    key delivers only the last, `use="ui"` picks the UI connection,
    `checkpoint()` aborts a stale fetch without `on_fail`, `role` is set.

- [x] 3. Retire: stop and close off the UI thread (design section 3)
  - `MonitoringSampler.stop(wait=False)` and the same for the supervisor; a
    stopped sampler reports no loss and no update.
  - `MyDBAApp._retire(previous, sampler, supervisor)` and a daemon thread
    `mydba-retire`: join the threads, then `previous.close(raise_if_busy=False)`
    (waits on the guard) and stop the tunnel. `apply_connection` and `disconnect`
    use it and return at once.
  - Done when: a disconnect with a slow tick running shows no `UI stall`.
  - Test: the call returns while the sampler thread is blocked; the old set is
    closed after the tick ends; a failing tick of a stopped sampler calls nothing;
    existing reconnect and supervisor tests pass.

- [x] 4. Object Browser: tree nodes, objects, DDL, sample data (design section 4, story 4)
  - Tree expansion: loading leaf, `key` per node, fill or error leaf, no double
    load.
  - `_open_object(kind, ...)`: loading panel, `_fetch_*_bundle` functions for
    table, view, routine, trigger, event (with `checkpoint()` between statements,
    `_load_optional` and `_load_ddl` as pure functions), `on_done` mounts the tabs
    and renders as before, `on_fail` uses `_show_load_error` with the load's role.
  - Sample data buttons: `_sample_load`, `LOADING` text, existing coloured output.
  - Done when: clicking a table at `DEBUG` shows only worker-thread `load` lines
    and no `Query on UI thread` warning.
  - Test (with `LatentConnection` and fake services): node expansion shows the
    loading leaf and fills in, a failure shows the error leaf; each object type
    shows the loading panel and then the tabs; selecting another object while one
    loads shows the later one and the stale fetch stops at a checkpoint; the
    sample buttons load in the background; no main-thread call.

- [x] 5. Administration: detail dialogs, kills, open in Workspace (design section 5, story 5)
  - Detail modals open at once with their static fields and a `LOADING` line;
    statement history, user grants, statement sample, and breakdown read through
    `BackgroundLoad(use="ui")` and render on arrival; `report_view_error` moves
    to `on_fail`.
  - `_run_kill` (Process List, Transactions, InnoDB Locks, Metadata Locks) runs on
    a worker; done: message and refresh; fail: `notify_failure`.
  - `TopQueriesView.action_open_in_workspace` reads the sample on a worker.
  - Done when: opening a detail dialog and killing a session on a slow link show
    no `UI stall`.
  - Test: each modal opens with `LOADING` and fills in or shows the error; kill
    runs on a worker, refreshes, and reports a failure; open-in-workspace.

- [x] 6. SQL Workspace autocomplete and the Monitoring fallback (design section 6, story 5)
  - `_get_schema_objects_cache` and `_get_schema_objects_for` answer at once from
    the cache (or `None`/`[]`) and start a background load that fills the cache
    and re-triggers the popup.
  - Monitoring `_sample_fallback` runs through `BackgroundLoad` and redraws on
    arrival.
  - Done when: typing in the editor with a cold cache sends no statement on the UI
    thread, and the popup refreshes when the cache arrives.
  - Test: a key press with an empty cache starts one background load and does not
    block; the popup is refreshed; a Monitoring tick without a Monitoring
    connection runs on a worker.

- [x] 7. Flows test (design section 8, story 1)
  - `tests/ui/test_ui_thread_free.py` with the `ui_thread_queries` fixture:
    connect, every screen and every Administration tab, tree nodes, every object
    type, sample buttons, a detail modal, a kill, typing in the SQL editor,
    Monitoring without a Monitoring connection, reconnect, disconnect.
  - Assert the fixture list and `LatentConnection.main_thread_calls()` are empty.
  - Done when: it passes, and fails if a UI-thread query is added back (checked
    once by hand).

- [x] 8. Slow-link test (story 6)
  - Extend `tests/ui/test_slow_link.py` (0.3 s per statement): the flows of task 7
    produce no `UI stall started` in `app.log`, and every `Screen shown` under
    250 ms.
  - Done when: it passes.

- [x] 9. Close the loop in code
  - Update comments and docstrings that say these loads run on the UI thread.
  - Run `make format lint typecheck test` and fix everything.
  - Done when: all four pass.

- [x] 10. Real-app check (you, with Kiro recording findings)
  - `make all` (local), then `.venv/bin/python -m mydba_tui --log-level debug`
    locally: expand tree nodes, click tables, views, procedures; the sample
    buttons; type in the SQL Workspace; open detail dialogs; kill your own test
    session; `X` reconnect; quit with `F10`.
  - The same on Aurora over the tunnel (Kiro will say when).
  - Kiro reads `app.log`: no `Query on UI thread`, no `UI stall` except what a
    worker's CPU use explains, loads on worker threads, one retire at reconnect.
  - Record before and after under "Findings" below.

- [x] 11. Documentation close-out
  - `docs/02-architecture.md` (the rule, `BackgroundLoad`, the retire thread, the
    UI connection for interactive reads), `docs/16-coding-standards.md` (how to
    load data, the detector), `docs/09-rendering.md` (loading and unavailable
    states), `docs/06-object-browser.md`, `docs/07-administration.md`,
    `docs/08-sql-workspace.md` (autocomplete refresh), `docs/17-decision-log.md`
    (MDBA-0029), `CHANGELOG.md`, `ROADMAP.md`, `docs/21-project-status.md` (spec to
    Completed, Active Spec to the next one).
  - Mark this file `Status: Done, <date>`.
  - Propose one commit message in the format of `.kiro/steering/workflow.md`
    (`type(scope): subject`, why, grouped bullets, `Docs:` line, test line). You
    commit.

## Findings

Before (Aurora run `0f7438`, after `workspace-exit-speed`):

| Event | Aurora over SSH |
|---|---|
| Expand a tree node (`browser.object_counts`, `browser.objects`) | `UI stall` 415 to 424 ms each |
| SQL Workspace autocomplete (`_get_schema_objects_cache`) | `UI stall` 425 ms |
| Open a user detail dialog | `UI stall` 487 ms |
| Select a table (about 10 statements) | about 3.3 s of UI freeze (from the code; not yet seen in a log) |
| Disconnect or reconnect with a tick running | up to 2 s (sampler stop join) |

Found while building (tests, no real server):

- `_start_load` (Administration views) still had an inline path on the UI thread when
  there was no Monitoring connection ("as before"). It now always runs on a worker, over
  the UI connection in that case. The flows test found it (`administration.*` queries
  with `screen=administration`).
- With a fake link of 0.3 s per statement, the whole walk (connect, Object Browser,
  every object kind, sample data, every Administration tab, a kill, a detail dialog,
  SQL Workspace autocomplete, Monitoring, reconnect, disconnect) produced no
  `UI stall`, no `Query on UI thread`, and every `Screen shown` under 250 ms, with and
  without a Monitoring connection.
- Test suite: 778 tests in about 2.5 minutes (it was 750 in about 1 minute); the slow
  tests are the Textual flows that wait for workers.

After (real runs, 2026-12-07, `--log-level debug`; local run `b01839` 322 s, Aurora run `25da28` 257 s):

| Event | Before (Aurora, run `0f7438`) | After |
|---|---|---|
| `Query on UI thread` warnings | not measured (the detector is new) | none, local and Aurora |
| `UI stall` lines | 415 to 487 ms on tree expansion, autocomplete, detail dialog; up to 2 s at exit | none, local and Aurora |
| Return to `main_workspace` (`elapsed_ms`) | 31 to 81 | 27 to 76 (Aurora) |
| Expand a node (`browser.object_counts`, `browser.objects`) | 0.32 s UI stall each | on a worker (`asyncio_*`), no stall |
| Open a table (`browser.object`, 10 statements) | about 3.3 s of UI freeze (from the code) | 3 288 ms on a worker, 1 008 ms for a second object; the UI stayed free |
| Sample data (`browser.sample_data`) | UI thread | 375 to 410 ms on a worker |
| Detail dialog (session) | 487 ms UI stall | opens at once, no stall |
| Clean exit | `Run stop` present | `Run stop` present (exit key `F10`) |

Third and fourth Aurora runs (`a037a4`, `77394e`, 2026-12-07):

- SQL Workspace autocomplete: `workspace.autocomplete` 318 ms on a worker, no stall.
- Server-side kill of the user's own connection, then `X`: `Connection lost`, reconnect on
  a worker (8.7 s, the UI free), `Reconnect finished`. Kill from the Administration panel:
  `Kill: session=… query_only=true result=ok` on a worker. A second `X` with the session
  alive: again clean. No `UI stall` and no `Query on UI thread` in the run.
- Two things the runs found, both fixed: the watchdog reported the shutdown as a stall
  (Textual stops its heartbeat timer before `on_unmount`; `MyDBAApp.exit()` now stops the
  watchdog first), and an SSH tunnel forwarder thread ended with an uncaught `EOFError`
  when a reconnect closed the old tunnel (`tunnel._forward_data` now ends quietly).
