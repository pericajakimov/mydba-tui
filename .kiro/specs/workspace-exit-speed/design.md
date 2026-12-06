# Workspace Exit Speed Design

Status: Approved, 2026-12-06 (both open questions answered: Monitoring connection for background reads; created tables appear after `R`)

Implements `requirements.md` in this folder. Facts about the current code were
read from the source (Textual 8.2.8) and from `app.log` and `sql.log` of two
real runs (local, and Aurora over an SSH tunnel). Nothing here was run yet.

## Overview

Four changes, one small new module:

1. **Connect:** server detection moves from the UI thread to the connect worker
   (story 1b).
2. **Object Browser resume:** a screen change no longer clears the tree or
   queries; it refreshes the schema list in the background (story 1).
3. **Dependency graph:** built once per connection, on a worker, at connect
   (story 2).
4. **Administration:** only the shown tab loads (story 3).

```
mydba_tui/ui/background.py   (new)  BackgroundLoad: run a read on the background
                                    connection, hand the result to the UI thread
app.py                       open_and_detect(), apply_connection(server_info=)
ui/screens/profiles.py       connect worker uses open_and_detect
ui/screens/main_workspace.py resume/mount/refresh logic, graph state, tree merge
ui/screens/administration.py no load in on_mount; skip hidden queued loads
```

## 1. Which connection runs the background reads (revises decision 2)

Decision 2 in `requirements.md` said "the UI connection, worker thread, with its
guard". Reading `connection/guard.py` changes that: on the UI thread the guard
never waits; it raises `ConnectionBusyError` at once when a worker holds the
lock. Everything in the Object Browser still queries on the UI thread over the
UI connection (until `ui-thread-free`). A graph build holding the UI connection
for about 3 s (Aurora) would make every click in the tree answer "connection
busy" for those seconds. That is a new defect, so the design uses the
**Monitoring connection** (ADR-0008: background loading), like Administration
loads. Cost: Administration loads and sampler ticks wait behind a build once
(they wait on a worker, the UI does not).

- Source of truth: `_background_connection(app)` (exists in
  `administration.py`): the Monitoring connection when it is open and not being
  reconnected, else `None`.
- Without a Monitoring connection (refused, or single-connection mode) the build
  is not started at connect. It starts when the user first opens the
  Dependencies tab or presses `R`, on a worker over the UI connection; the busy
  message for clicks during those seconds is accepted in that rare case.
- Needs a decision from the user: see Open Questions 1.

## 2. `BackgroundLoad` (new, `ui/background.py`)

A small, reusable class for "read on a worker, deliver to the UI". It generalizes
what `_start_load` does for views and carries no view-specific state, so
`ui-thread-free` can adopt it.

```python
class BackgroundLoad(Generic[T]):
    def __init__(self, widget: Widget, source: str) -> None: ...
    def start(
        self,
        fetch: Callable[[Connection], T],     # runs on the worker
        on_done: Callable[[T], None],         # runs on the UI thread
        on_fail: Callable[[BaseException], None],
        *,
        rows: Callable[[T], int | None] = ...,    # for the log line
        fallback_ui_connection: bool = False,
    ) -> bool: ...                            # False: not started (no connection)
    def cancel(self) -> None: ...             # drop the pending result
    @property
    def running(self) -> bool: ...
```

Behavior:

- **Latest wins.** Each `start` takes a token; `on_done` and `on_fail` run only
  if the token is still current and the widget is attached. A second `start`
  while one runs is allowed (the first result is dropped); it does not run two
  fetches at once (the second waits on the guard).
- **Connection and guard.** Chooses `_background_connection(app)`; with
  `fallback_ui_connection` and none available, the UI connection (worker
  waits on the guard). The worker holds `conn.guard.hold()` for the fetch, like
  `_start_load`.
- **Timing and log.** The fetch runs inside `timed(source, role)`, so the load
  line (`DEBUG`; `INFO` when slow or failed) appears with the right thread name.
- **Hand-over.** `app.call_from_thread(deliver)`, as `_start_load`; ignored when
  the app is exiting.
- **No widget access in the worker.** `fetch` receives the guarded connection
  only.
- `_start_load` is not changed except for the two fixes in section 6.

## 3. Connect: detection off the UI thread (story 1b)

Today `apply_connection` (UI thread) calls `detect(tool.connection)`: 7
statements, about 2.3 s on Aurora (`server.detection@ui` in `sql.log`).

- New `MyDBAApp.open_and_detect(profile, password) -> tuple[ConnectionSet,
  ServerInfo | None]`: runs `ConnectionSet.open`, then `detect()` on the tool
  connection, inside `timed("server.detection", "ui")`. It is called only from
  worker threads. A detection failure returns `None` for the info (as `detect`
  already never raises).
- `apply_connection(profile, cset, server_info=None)`: when `server_info` is
  given it is used; when `None` it runs `detect` inline as today (keeps tests
  and any other caller working).
- The three connect paths call it from their workers: the profiles screen
  (`_connect_worker`), the CLI (`_cli_connect_worker`), and the manual
  reconnect (`_reconnect_worker`). Each passes the result on in its
  `call_from_thread`.
- The status bar already shows "Connecting to ..." until `apply_connection` runs,
  so nothing new is shown (the story 1b criterion).
- No change to which statements detection sends (that is
  `remote-connection-speed`).

Resulting stall at connect on Aurora: the 5.7 s freeze is gone; the worker line
`profiles.connect` grows by the detection time (about 2.3 s) instead.

## 4. Object Browser (`main_workspace.py`)

### State

```python
self._tree_epoch: object | None     # the ConnectionSet the tree was built for
self._graph_epoch: object | None    # the ConnectionSet the graph was built for
self._dep_state: str                # "idle" | "building" | "ready" | "error"
self._schema_load = BackgroundLoad(self, "browser.schemas")
self._graph_load = BackgroundLoad(self, "browser.dependency_graph")
```

`epoch` is `app.connections` (the object identity of the current set). A new
connect or manual reconnect creates a new set; an automatic restore of the UI or
Monitoring connection keeps the set, so nothing reloads for it (the metadata is
the same server).

### Mount and resume (replaces the current behavior)

`on_mount` and `on_screen_resume` become one `_refresh_on_show()`:

1. `_sync_status_bar()` (no query).
2. If there is no connection: do nothing.
3. If `app.connections is not self._tree_epoch` (first show, or after a
   connect or reconnect): **full reload**: clear the tree, reset the content
   panel (as `reload_after_reconnect` does today), start `_schema_load` with
   `fetch = get_schemas`, `on_done = _fill_tree`. The tree shows
   `Loading schemas ...` until it arrives.
4. Else (an ordinary return): leave the tree and content as they are, start
   `_schema_load` with `on_done = _merge_schemas`.
5. If `app.connections is not self._graph_epoch` and no graph build is running:
   `_start_graph_build(manual=False)`.
6. Focus the tree (as today).

`_merge_schemas(names)`: compare with the root's children; if equal, do nothing.
Otherwise remove nodes that are gone and add new ones in sorted position;
nodes the user expanded keep their children and expanded state. If the selected
schema disappeared, show the placeholder (the existing "select an object" text).

`reload_after_reconnect()` (called by the app after a manual reconnect and when
the visible screen needs a reload) = steps 3 and 5 with a forced full reload.

### Refresh key `R`

`action_refresh` today only rebuilds the graph. New: full reload of the tree
(step 3, keeping the user in place if the selected object still exists is
**out of scope**; the tree is rebuilt) and a manual graph build
(`manual=True`, which shows the toast). Documented in `docs/06-object-browser.md`
and the footer text stays "Refresh".

A table created in the SQL Workspace shows in the schema's object list after
`R`. On an ordinary return only the schema list is merged. This is a trade-off
of requirement 1 ("no visible reset"); see Open Questions 2.

### Dependency graph

```python
def _start_graph_build(self, *, manual: bool) -> None:
    started = self._graph_load.start(
        fetch=build_dependency_graph,               # (connection) -> DependencyGraph
        on_done=self._on_graph_built,
        on_fail=self._on_graph_failed,
        rows=lambda g: len(g.objects),
        fallback_ui_connection=manual,
    )
    if started:
        self._dep_state = "building"
        if manual: self.notify("Building dependency graph...")
```

- `_on_graph_built(graph)`: store `_dep_graph`, `_graph_epoch = app.connections`,
  `_dep_state = "ready"`; if the Dependencies tab is showing, re-render it; a toast
  with the counts only when `manual`.
- `_on_graph_failed(exc)`: `_dep_state = "error"`, `notify_failure(...)` as today
  (source `browser.dependencies`); the rest of the browser is unaffected.
- The Dependencies tab (`_render_dependencies_tab`) shows three texts: building
  ("Dependency graph is being built ..."), error (the classified message and
  "Press R to retry"), and the content. The old text "Use Refresh (r) to build"
  is for `idle` only.
- Without a Monitoring connection `_start_graph_build(manual=False)` is skipped
  (section 1); `_dep_state` stays `idle` and the tab says "Press R to build".
- The graph build is CPU-heavy as well (parsing every view definition,
  `dependencies.py`, `_parse_references`: 0.4 s locally). On a worker it shares the
  interpreter lock with the UI thread, so the UI stays responsive but can be a
  little less smooth while it runs. The design measures this in task 6; if
  `UI stall` shows up, the parse is split into chunks that release the lock (a
  `time.sleep(0)` every N objects).

## 5. Reload keys and the SQL Workspace

`WorkspaceScreen` is unchanged. Returning from it triggers step 4 only (one
background statement, `browser.schemas`, no stall).

## 6. Administration (story 3)

Cause (read from the code): `LiveTableView.on_mount` calls `_load_deferred()` for
every view, and `TabbedContent` mounts all tab panes at once, so all 15 views
start a load. The Performance sub-tabs do the same (`PerfGridView` inherits it).
The tab-change handler already loads the shown tab through `refresh_data()` (it
also fires for the first tab, seen in the log as `Tab shown ...
tab-processlist`), so the `on_mount` load is redundant for the active tab and
wrong for the others.

Changes:

1. `LiveTableView.on_mount` only sets up the columns. It no longer calls
   `_load_deferred()`. `refresh_data()` (called by the screen's tab handler, and
   by the Performance handler for its active sub-tab) is the first-load trigger,
   as it already is for `KeyValueView`, `ReplicationView`, and `InnoDbStatusView`.
   If the tab handler turns out not to fire for the initial tab in some case
   (checked in a test), `AdministrationScreen.on_mount` calls `refresh_data()`
   for the active pane once.
2. Skip queued loads of hidden tabs. `_start_load`'s worker takes the guard, then
   checks a plain flag `view._wanted` (set on the UI thread: `True` when the view
   is on the shown tab, `False` when it is hidden; maintained by
   `AdministrationScreen.on_tabbed_content_tab_activated` and the screen's
   suspend and resume). If the flag is `False` the worker skips the fetch and
   hands back a no-op, so `_loading` is cleared and the next activation loads.
   Reading a bool from the worker is safe; no widget is touched. A load the user
   started by `R` or a live tick on the shown tab always runs.
3. The comment in `_load_deferred` ("keeps the DB query on the UI thread") is
   updated; the method still paints "Loading..." and starts the load on the next
   tick.

Expected effect on the Aurora run: opening Administration shows one load
(`administration.process`) instead of 15; a tab switch shows one load (as
today).

## 7. Logging

- `server.detection` and `browser.dependency_graph` get `load` lines through
  `timed` (role `ui` for detection, `monitoring` for the graph).
- `browser.schemas` keeps its source name; its line now shows a worker thread
  name and role `monitoring`.
- A `DEBUG` line `Graph build skipped: no background connection` when step 5
  does not start one.

## 8. Tests

Existing style, no real server. A `LatentConnection` fake (new, in
`tests/ui/`) records the thread name of every cursor call and sleeps a
configurable time per statement (default 0 for fast tests, 0.3 for the slow
link test).

- **No query on the UI thread on resume:** mount the Object Browser, push and
  pop another screen; assert every recorded call came from a non-main thread
  and the tree and content were not cleared.
- **No stall at 0.3 s per statement:** same flow with delay; assert the
  `Screen shown ... elapsed_ms` is under 250 ms and the log has no
  `UI stall` (reuses `applog` and the watchdog).
- **Full reload vs merge:** first show and a new `ConnectionSet` do a full reload;
  a plain return does a merge (new schema appears, expanded node keeps children).
- **Graph:** built once per set (a second resume does not start one), rebuilt on
  `R`; building, ready, error states render the right tab text; no build without
  a Monitoring connection at connect.
- **`BackgroundLoad`:** latest wins (first result dropped), detached widget ignored,
  exception goes to `on_fail`, timed line written.
- **Connect:** `open_and_detect` runs `detect` on the calling (worker) thread;
  `apply_connection(server_info=...)` sends no statement on the UI thread;
  `apply_connection` without it still works.
- **Administration:** opening the screen with a fake Monitoring connection starts
  exactly one load; switching to another tab starts one more; a queued load of a
  tab that was left is skipped and loads on the next visit.
- Existing Administration and Object Browser tests keep passing unchanged except
  where they relied on the load in `on_mount`.

## 9. Risks

| Risk | Handling |
|---|---|
| Monitoring connection busy during a long graph build delays Administration loads and ticks | Accepted once per connect; shown in `app.log` (`load ... browser.dependency_graph ms=...`); revisit with `remote-connection-speed` (fewer statements) |
| Stale object lists after DDL in the Workspace (ordinary return only merges schemas) | `R` reloads; Open Question 2 |
| `_on_screen_resume` and the Object Browser's own `on_screen_resume` both run on resume | Already the case with the mixin; the Browser's handler is the only place that starts loads |
| Skipped hidden load leaves a view empty | `refresh_data()` loads when its items are empty on the next activation (tested) |
| Graph parse competes for the interpreter lock | Measure in task 6; chunk if needed |
| Worker result arrives after reconnect (old epoch) | Token plus epoch check in `on_done`: a result for an older set is dropped |

## Decisions

1. **Background reads use the Monitoring connection**, not the UI connection
   (revises decision 2 of the requirements; reason in section 1).
2. **One small `BackgroundLoad` class** instead of generalizing `_start_load` now;
   `ui-thread-free` decides whether to merge them.
3. **Epoch = the `ConnectionSet`**: full reload on a new set, merge otherwise.
4. **`R` is a full reload plus a graph build.**
5. **Detection runs in the three connect workers through `open_and_detect`.**
6. **No load in `LiveTableView.on_mount`**; the tab handler is the single trigger.

## Open Questions

(None. Answered 2026-12-06.)

1. Monitoring connection for the graph and the schema refresh: **approved**
   (decision 1 above).
2. Created tables appear after `R` or a reconnect, not on an ordinary return:
   **approved**. Refreshing object lists after Workspace statements may come
   later.
