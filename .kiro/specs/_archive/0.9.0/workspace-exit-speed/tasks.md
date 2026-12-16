# Workspace Exit Speed Tasks

Status: Done, 2026-12-06

Spec: `requirements.md` (stories 1, 1b, 2, 3, 4), `design.md`.

Execution plan: Kiro implements tasks 1 to 7 in one run, ticking each box as it
finishes, then runs `make format lint typecheck test`. You then run `make all`
and try the app locally (task 8), and on Aurora when you are ready (Kiro tells
you; run with `--log-level debug`). After you confirm, Kiro does task 9 (docs)
and proposes one commit message. If task 4 or 5 turns out larger than expected,
Kiro stops at that boundary and reports.

Use the Makefile for everything: `make lint`, `make typecheck`, `make test`.

Rules for every task (project memory and `design.md`):

- A worker never touches a widget. Results reach the UI thread only through
  `app.call_from_thread`.
- Every use of a connection holds its guard; no new timer or thread uses the
  shared connection without it. The UI thread never waits on the guard.
- No SQL text, row data, or password reaches `app.log`.
- Do not add private attributes with names Textual uses (`_running`, `_loading`
  on screens, and so on). Grep Textual first, and cover new state with a test
  that mounts the real screen.
- Behavior the user sees stays the same, except what the requirements change.

- [x] 1. Test fakes and the loader (design sections 2, 8)
  - Add `ui/background.py` with `BackgroundLoad` (start, cancel, running, latest
    wins, epoch-safe delivery, `timed` line, Monitoring connection with the
    optional UI-connection fallback).
  - Add a test double `LatentConnection` (`tests/ui/`): records the thread name
    of every cursor call, sleeps a configurable time per statement.
  - Done when: `ruff` and `mypy` pass.
  - Test: `tests/ui/test_background_load.py`: latest wins (first result
    dropped), detached widget ignored, exception goes to `on_fail`, timed line
    written with a worker thread name, no connection returns `False`, fetch runs
    off the main thread.

- [x] 2. Server detection off the UI thread (story 1b, design section 3)
  - `MyDBAApp.open_and_detect(profile, password)`: opens the set, runs `detect()`
    inside `timed("server.detection", "ui")`; worker use only.
  - `apply_connection(profile, cset, server_info=None)`: uses the given info;
    runs `detect` inline when `None`.
  - The profiles screen (`_connect_worker`), the CLI (`_cli_connect_worker`), and
    the manual reconnect (`_reconnect_worker`) call it and pass the info on.
  - Done when: a connect sends no statement from the UI thread.
  - Test: `open_and_detect` runs `detect` on the calling thread;
    `apply_connection(server_info=...)` sends no statement; without it behavior
    is unchanged; existing reconnect tests pass.

- [x] 3. Administration loads only the shown tab (story 3, design section 6)
  - `LiveTableView.on_mount` sets up columns only; no `_load_deferred()` there.
    Update the `_load_deferred` comment.
  - Confirm the tab handler fires for the first tab (and for the Performance
    sub-tab); if not, `AdministrationScreen.on_mount` calls `refresh_data()` for
    the active pane once.
  - Add `view._wanted` (plain bool, set on the UI thread by the tab handler and
    screen suspend and resume); the `_start_load` worker skips a load of a hidden
    view after taking the guard and clears `_loading` through the UI thread.
  - Done when: opening Administration at `DEBUG` shows one `load` line (the
    Process List), a tab switch one more.
  - Test: opening starts exactly one load; switching starts one more; a queued
    load of a left tab is skipped and loads on the next visit; Performance loads
    only its active sub-tab; `R` and live ticks on the shown tab still load.

- [x] 4. Object Browser: no query and no reset on resume (story 1, design section 4)
  - State: `_tree_epoch`, `_graph_epoch`, `_dep_state`, the two
    `BackgroundLoad` objects.
  - One `_refresh_on_show()` for mount and resume: full reload when
    `app.connections` is not the tree's epoch (clear, reset content, show
    "Loading schemas ...", fill when the worker answers); otherwise leave tree and
    content alone and run the schema read in the background with
    `_merge_schemas` (add and remove nodes in sorted order, keep expanded nodes
    and their children, placeholder if the selected schema is gone).
  - `reload_after_reconnect` forces the full reload.
  - `R` (`action_refresh`): full reload plus a manual graph build.
  - Done when: leaving and returning keeps the tree and content, and
    `app.log` shows one background `browser.schemas` line and no `UI stall`.
  - Test (with `LatentConnection`): resume sends no call from the main thread; a
    new `ConnectionSet` does a full reload; a plain return merges (new schema
    appears, expanded node keeps its children, removed selected schema shows the
    placeholder); `R` reloads.

- [x] 5. Dependency graph on a worker, built once (story 2, design section 4)
  - `_start_graph_build(manual)` on the Monitoring connection through
    `BackgroundLoad` (UI-connection fallback only when `manual`); `timed` source
    `browser.dependency_graph` with the object count as rows.
  - Start it from `_refresh_on_show` when the epoch changed and no build runs;
    never on an ordinary return; `DEBUG` line when skipped for lack of a
    background connection.
  - Dependencies tab texts for idle, building, error (classified message and
    "Press R to retry"), ready; re-render when the build finishes while the tab
    is shown. Toast only for a manual build.
  - Done when: a second resume starts no build; at connect the graph is built in
    the background and the tab fills in.
  - Test: built once per set; rebuilt on `R`; building, ready, and error render
    the right text; no build at connect without a Monitoring connection; a result
    for an older set is dropped; a failure reports through `notify_failure` and
    leaves the browser usable.

- [x] 6. Slow-link regression test and CPU check (story 4)
  - One test with `LatentConnection` at 0.3 s per statement: connect, open the
    Object Browser, go to the SQL Workspace and back, open Administration and
    switch a tab. Assert: no main-thread statement, `Screen shown` for
    `main_workspace` via `pop` under 250 ms in `app.log`, no `UI stall`,
    Administration open produces one load line.
  - Measure the graph parse with a large fake definition set on a worker while
    the watchdog runs; if a `UI stall` appears, split the parse into chunks that
    release the interpreter lock (`time.sleep(0)` every N objects) and keep the
    test as the guard.
  - Done when: the test passes and the measurement is recorded in "Findings".

- [x] 7. Close the loop in code
  - Update comments and docstrings that said these loads run on the UI thread
    (`_load_deferred`, the Object Browser methods).
  - Run `make format lint typecheck test` and fix everything.
  - Done when: all four pass.

- [x] 8. Real-app check (you, with Kiro recording findings)
  - Run `make all` (local), then `mydba --log-level debug` locally: go from the
    SQL Workspace, Administration, and Monitoring back to the Object Browser;
    open Administration and a few tabs; reconnect with `X`; press `R`.
  - Then the same on the Aurora profile over the tunnel (Kiro will say when).
  - Check `~/.config/mydba/logs/app.log`: `Screen shown ... name=main_workspace
    via=pop` under 250 ms, no `UI stall` on screen changes or at connect, the
    graph `load` line (`browser.dependency_graph`) on a worker, one Administration
    load at open, no password or SQL.
  - Record the numbers (before and after) under "Findings" below.

- [x] 9. Documentation close-out
  - `docs/06-object-browser.md` (no reset on return, `R` meaning, the graph
    states), `docs/07-administration.md` (a tab loads when first shown),
    `docs/02-architecture.md` (server detection and the Object Browser background
    reads; the Monitoring connection also builds the graph), `README.md` and
    `ROADMAP.md` if text changed, `CHANGELOG.md` (`[Unreleased]` > Changed and
    Fixed), `docs/21-project-status.md` (spec to Completed, Active Spec to
    `ui-thread-free`), and an ADR-style note in `docs/17-decision-log.md` only if
    the Monitoring-connection decision needs one (MDBA-0029 is reserved for
    `ui-thread-free`).
  - Mark this file `Status: Done, <date>`.
  - Propose one commit message. You commit.

## Findings

Before (from the `app-logging` runs):

| Event | Local | Aurora over SSH |
|---|---|---|
| Return to `main_workspace` (`elapsed_ms`) | 321 to 388 | 3 208 to 3 370 |
| UI stall on return (`total_ms`) | 363 to 482 | 3 274 to 3 400 |
| Freeze after connect (`total_ms`) | 415 | 5 715 |
| Loads started when Administration opens | 15 | 15 |

Measured while building (tests, no real server):

- With a fake link of 0.3 s per statement, returning to the Object Browser from the
  SQL Workspace, Administration, and Monitoring took 9 to 48 ms (`Screen shown ...
  via=pop`), with no `UI stall` and no statement on the UI thread. Before: 3 208 to
  3 370 ms on Aurora.
- Administration opens with one load (process list); a tab switch adds one.
- Graph parse on a worker (3 000 definitions, 2.9 s of CPU): the UI-like loop was
  delayed at most 9 ms per wake, no stall, so no chunking was added. A test guards it
  (`test_graph_parse_on_a_worker_does_not_starve_the_ui_thread`).
- Cause found for the Administration burst: Textual runs `on_mount` of every class in
  the MRO, so `LiveTableView.on_mount` started a load for all views, including the
  Performance grids whose own `on_mount` said "no auto-load".

New finding (not fixed here, for `ui-thread-free`): `MyDBAApp.disconnect()` and the
reconnect path call `MonitoringSampler.stop()` on the UI thread, which joins the
sampler thread for up to 2 s while a slow tick is running (a 2 013 ms `UI stall` in the
slow-link test teardown).

After (real runs, 2026-12-06, `--log-level debug`):

| Event | Local | Aurora over SSH |
|---|---|---|
| Return to `main_workspace` (`elapsed_ms`) | 20 to 65 | 31 to 81 (was 3 208 to 3 370) |
| UI stall on return from another screen | none | none (was 3 274 to 3 400) |
| Freeze after connect | none | none (was 5 715); the connect worker takes 8.9 s instead, 2.2 s of it detection |
| Loads when Administration opens | 1 | 1 (was 15), one more per tab switch |
| Dependency graph | in the background, once per connect | `browser.dependency_graph` 2.87 s on a worker, 928 objects, at connect and on `R` |

The user's own verdict on Aurora: no waiting, everything responsive.

Stalls still seen on Aurora (each 415 to 487 ms, one statement on the UI thread; all
outside this spec, input for `ui-thread-free`): expanding a tree node
(`browser.object_counts`, `browser.objects`, 0.32 s each), SQL Workspace autocomplete
(`_get_schema_objects_cache`), opening a user detail dialog (Administration), and the
sampler `stop()` join at exit.
