# UI Thread Free Design

Status: Approved, 2026-12-06 (single-connection wait with a named loading text; detail modals open at once)

Implements `requirements.md` in this folder. The list of places that still query
on the UI thread was found by reading the code (`ui/` and `app.py`, an AST scan
for `.connection` and `.cursor(` use) and from the Aurora run `0f7438`
(`UI stall` stacks). Nothing here was run yet.

## Overview

Five parts. The first one makes the rest checkable.

1. **Detector.** `log_sql` knows the calling thread; a statement on the UI thread
   writes a `WARNING`, and a test fixture can fail on it.
2. **`BackgroundLoad` grows** (keys, the UI connection, cancel points, role) and
   gets tiny helpers for the loading text.
3. **Connect and retire.** Stopping the sampler and supervisor and closing the
   old connections move to a short-lived thread.
4. **Screens migrate** in order: Object Browser, Administration details and
   kills, SQL Workspace autocomplete, Monitoring fallback.
5. **Tests and docs.** A flows test with a latent connection, ADR-0029.

```
logging/sql_log.py       log_sql: UI-thread check (new)
ui/background.py         BackgroundLoad: key, use="ui", checkpoint(), role; LOADING text
app.py                   _retire(): stop sampler/supervisor and close off the UI thread
services/monitoring_sampler.py   stop(wait=False); a stopped sampler reports nothing
ui/screens/main_workspace.py     tree nodes, object tabs, DDL, sample data in the background
ui/screens/administration.py     detail modals, kills, open-in-workspace in the background
ui/screens/workspace.py          autocomplete caches in the background
ui/screens/monitoring.py         fallback sample in the background
tests/ui/                        flows test, fixture ui_thread_queries
```

## 1. The detector (story 1)

`log_sql(sql, duration, source)` is called after every statement the tool sends,
on the thread that sent it. New, at the end of `log_sql` (before returning):

```python
if threading.current_thread() is threading.main_thread():
    _report_ui_thread_query(source, duration)
```

- `_report_ui_thread_query` (new, in `logging/sql_log.py`, no SQL in its
  arguments): writes `WARNING` to the logger `mydba.ui`:
  `Query on UI thread: source=<source> ms=<n> screen=<name>` (screen from
  `logging.nav.current_screen_name()`); at `DEBUG` it adds the stack
  (`traceback.format_stack`, formatted only when `DEBUG` is on). It also calls a
  module-level `ui_thread_query_hook` (a list of callables, empty in production)
  that tests use.
- "UI thread" = the main thread, the same test the connection guard uses
  (`guard._on_ui_thread()`). The guard's function is reused.
- `app.log` never gets SQL text. The SQL log is unchanged.
- Fixture `ui_thread_queries` (in `tests/conftest.py`): installs a hook that
  collects `source` strings, yields the list, and removes the hook. Flow tests
  assert `== []`. Unit tests of services that call them on the test thread do not
  use the fixture, so they are unaffected.

Every statement of the tool goes through `log_sql` (project rule, `docs/coding-standards.md`), so
the detector sees them all; statements sent through the Workspace's own
`cursor.execute` also log through `log_sql`.

## 2. `BackgroundLoad`, extended (stories 2 and 3)

Additions to `ui/background.py` (existing behavior stays):

```python
class LoadCancelled(Exception): ...

def checkpoint() -> None:
    """Called inside a fetch between statements: raises LoadCancelled when a
    newer load with the same key has started."""

class BackgroundLoad[T]:
    def start(self, fetch, on_done, on_fail, *,
              rows=None,
              use: Literal["background", "ui"] = "background",
              fallback_ui_connection: bool = False,
              key: Hashable = None) -> bool: ...
    @property
    def role(self) -> ConnectionRole | None: ...   # of the last started load
```

- **`use="ui"`** runs on the UI connection (`app.db_connection`, which is the
  Workspace connection in single-connection mode). It is for what the user asked
  for (open an object, expand a node, a detail dialog, a kill). **`"background"`**
  stays the Monitoring connection (graph, schema merge, Administration grids).
  After this spec the UI connection has no UI-thread user, so the guard's
  "Connection busy" on the UI thread can no longer happen there; it remains for
  the Workspace connection.
- **`key`.** Tokens are per key (a dict), so several loads of one widget can be
  in flight when they are independent (tree nodes), while the same key is
  latest-wins (object selection, one key). `cancel(key)` drops one.
- **`checkpoint()`.** The worker sets a thread-local "current token getter"
  before calling `fetch`. A fetch that sends several statements calls
  `checkpoint()` between them; if the user has already chosen something else it
  raises `LoadCancelled`, the worker releases the guard, and nothing is
  delivered (no `on_fail`). This keeps a stale 3-second bundle from blocking the
  load the user is waiting for. The guard is held for the whole fetch (an
  `execute` and its `fetch` must not be separated by another thread's
  statement), so checkpoints are the only interleave point.
- **`role`.** `on_fail` handlers pass it to `report_view_error(..., role=...)` so
  a lost connection is marked for the right role (the existing view code does the
  same with `view._load_role`).
- **Loading text.** `LOADING = "[cyan]⟳ Loading…[/cyan]"` (the text Administration
  already uses) and `loading(what)` returning `"[cyan]⟳ Loading {what}…[/cyan]"`
  live in `ui/background.py`. The state names (`loading`, `ready`, `empty`,
  `unavailable`, `error`) stay as they are in each screen; the existing
  `error_markup` and the "unavailable vs empty" rule are reused. No new state
  class: the screens differ too much, and a shared class would only hold a
  string.
- `_start_load` (Administration views) is **not** merged in this spec. It carries
  view-specific state (`_loading`, `_load_conn`, `_wanted`) that its 12 views rely
  on. It already meets the rule. Merging is a later cleanup if it pays off.
- **Single-connection mode:** the UI connection is the Workspace's, so a load
  waits on the guard while a statement runs and shows "Loading…" until then
  (before: "Connection busy" at once). Accepted; the text can say
  "waiting for the SQL Workspace statement" when `guard.is_busy()` at start.

## 3. Connect, disconnect, and retire (app.py)

Today, on the UI thread: `apply_connection` and `disconnect` call
`_stop_background()` (sampler `stop()` joins up to 2 s, supervisor `stop()` up to
2 s) and `previous.close(raise_if_busy=False)`. `ConnectionSet.close` also stops
the SSH tunnel. On the UI thread `conn.close()` cannot wait for a busy guard (the
exception is swallowed and the connection is left open), which is why the join
comes first.

New `MyDBAApp._retire(previous, sampler, supervisor)`:

1. On the UI thread, at once: set `self.sampler = None`, `self.supervisor =
   None`, and point everything at the new set (as `apply_connection` already
   does). Call `sampler.stop(wait=False)` and `supervisor.stop(wait=False)`: they
   only set their stop events.
2. Start a daemon thread `mydba-retire` that: joins the sampler and supervisor
   threads (timeout 5 s), then `previous.close(raise_if_busy=False)`. On a worker
   `conn.close()` waits for the guard, so a tick still running finishes first and
   nothing closes under a query. Then it stops the tunnel (inside `close`).
3. `MonitoringSampler._failed` and `on_update`/`on_lost` do nothing once the
   sampler is stopped (`self._stop.is_set()`), so a tick that fails because the
   old connection was closed cannot mark the new connection lost.
4. `app.exit` still waits for nothing; the retire thread is a daemon.

`ConnectionSet.close(raise_if_busy=True)` (used when the user quits with a
statement running) keeps its meaning; `_retire` always passes `False`, as today.
Tests: sampler stop does not block (`wait=False`), the retire thread closes the
old set after the sampler's tick, and a failing tick of a stopped sampler calls
nothing.

## 4. Object Browser (`main_workspace.py`, story 4)

Everything below uses `BackgroundLoad(self, ...)` with `use="ui"`.

### Tree nodes

`on_tree_node_expanded` for a schema or category node starts a load with
`key=id(node)` (or the node's identity) and shows a child leaf
`Loading …` (data `None`, so the existing handlers ignore it). `fetch` is the
existing `get_object_counts` or `get_objects`; `on_done` removes the leaf, adds
the children, and sets `data["loaded"] = True`; `on_fail` removes the leaf, adds
`Could not load (R to retry)`, and reports through `notify_failure`. A node that
is collapsed and expanded again while loading is not loaded twice
(`data["loading"]` flag). The `timed` lines and sources
(`browser.object_counts`, `browser.objects`) stay.

### Object selection (table, view, routine, trigger, event)

`on_tree_node_selected` for an object calls `_open_object(kind, schema, name)`:

1. Show `loading("schema.name")` in the content panel (no tabs yet), set
   `_selected_*`.
2. Start `_object_load` (`key="object"`, latest wins) with a fetch that is the
   existing sequence for that kind, moved into a function that returns a plain
   bundle (a `dict`): `_fetch_table_bundle(conn, schema, table)` runs
   `get_table_info`, `get_table_columns`, ..., `get_table_grants` (using the
   existing `_load_optional` logic for the two optional reads) and the DDL read,
   calling `checkpoint()` between statements. Views, routines, triggers, and
   events get the same split (`_fetch_view_bundle` and so on).
3. `on_done(bundle)`: if the selection is still that object, copy the bundle into
   the `_table_*` fields, mount the tabs (`_TableMetadataTabs`, and so on), and
   render the General tab, as the current code does after its queries.
4. `on_fail`: `_show_load_error(exc, source)` as today (`report_view_error` with
   the load's `role`).

The seven `_show_*_tabs` methods keep their rendering; only the query half moves.
`_load_optional` and `_load_ddl` become pure functions of the connection that the
fetch calls (they no longer call `report_view_error`; the DDL error is returned in
the bundle and reported in `on_done`).

On Aurora a table still takes about 3 s to appear (10 statements at 0.33 s); the
panel says "Loading `schema.table` …" meanwhile and the keys keep working. Fewer
statements is `remote-connection-speed`.

### Sample data

`on_button_pressed` (first or last 5 rows) starts `_sample_load` (`key="sample"`)
with `get_sample_data`; the results area shows `LOADING` meanwhile; `on_done`
renders the existing coloured vertical output.

## 5. Administration details and kills (`administration.py`, story 5)

- **Detail modals** (`_SessionDetailScreen`, `_TransactionDetailScreen`,
  `_LockDetailScreen`, `_MetadataLockDetailScreen`, `_UserDetailScreen`,
  `_StatementDetailScreen`, `_BreakdownDetailScreen`, `_KeyValueDetailScreen`
  where it reads): the modal opens with its static fields and a `LOADING` line
  for the part that needs the server; `on_mount` starts a `BackgroundLoad`
  (`use="ui"`) that reads statement history, grants, the statement sample, or the
  breakdown; `on_done` renders the existing markup. `_load_statement_history`,
  `_UserDetailScreen._load_grants`, `_StatementDetailScreen._load_sample`, and
  `_BreakdownDetailScreen._fetch` become fetch functions; the `report_view_error`
  calls move to `on_fail`.
- **Kills** (`_run_kill` in the Process List, Transactions, InnoDB Locks, and
  Metadata Locks views): `BackgroundLoad.start(lambda conn: kill_session(conn,
  id, query_only=...), on_done=killed, on_fail=failed, use="ui")`. `killed` shows
  the message and calls `action_refresh()`; `failed` is today's
  `notify_failure(..., "administration.kill")`. The existing `kill` log line
  (`log_kill`) is written by the service on the worker.
- **`TopQueriesView.action_open_in_workspace`**: reads the statement sample on a
  worker, then pushes the snippet into the Workspace in `on_done`.
- Views that load through `_start_load` need no change.

## 6. SQL Workspace helpers and the Monitoring fallback (story 5)

- **Autocomplete** (`workspace.py`): `_get_schema_objects_cache()` and
  `_get_schema_objects_for(schema)` today query when the cache is empty, on a key
  press. New behavior: they return the cache or `None`/`[]` at once; when the cache
  is missing they start a `BackgroundLoad` (`use="ui"`, `key="autocomplete"` or
  `("schema", name)`) that fills `app._autocomplete_cache` or
  `app._schema_objects_map`, then calls `_trigger_autocomplete()` again if the
  editor still has focus and the same prefix. Until the cache is there the popup
  offers keywords and what is already known, so typing never waits. The existing
  cache invalidation (`_invalidate_metadata_caches`) is unchanged.
- **Reading the current database** after a run (`_read_workspace_database`) already
  runs on the run's worker (it says "still holding the connection"); nothing to do.
  Cancel (`_send_kill_query`) runs on its own worker; checked.
- **Monitoring fallback** (`monitoring.py`, `_sample_fallback`): when there is no
  Monitoring connection the screen samples on the UI thread with
  `sampler.sample_once(connection)`. New: `_fallback_load =
  BackgroundLoad(self, "monitoring.tick")`; the timer calls
  `_fallback_load.start(lambda _conn: sampler.sample_once(ui_connection),
  on_done=lambda ok: self.redraw(), on_fail=..., use="ui")` unless one is
  running. The result is redrawn when it arrives.

## 7. Logging

- Every migrated read keeps its `timed` line (source names unchanged), now with a
  worker thread name and role `ui`.
- The detector line: `WARNING mydba.ui: Query on UI thread: source=... ms=...
  screen=...` (DEBUG adds the stack).
- `DEBUG` line `Load cancelled: source=...` when `checkpoint()` stops a stale
  fetch.

## 8. Tests

Existing style; no real server. `LatentConnection` (exists) is extended with a
`description = []` cursor (done) and a script of results per statement when a
flow needs rows.

- **Detector:** `log_sql` on the main thread writes the `WARNING` and calls the
  hook; on a worker thread it does not; no SQL in `app.log`.
- **`BackgroundLoad`:** per-key latest wins (two keys both deliver; one key
  delivers only the last), `use="ui"` picks the UI connection, `checkpoint()`
  aborts a stale fetch without `on_fail`, `role` is set.
- **Retire:** `apply_connection` and `disconnect` return without joining (patch the
  sampler thread to block; the call returns at once and the close happens when
  the tick ends); a stopped sampler reports no loss.
- **Object Browser:** expanding a node shows the loading leaf, fills in, reports a
  failure; selecting a table, view, routine, trigger, and event shows the loading
  panel and then the tabs; selecting another object while one loads shows the
  later one and the stale fetch stops at a checkpoint; the sample buttons load in
  the background.
- **Administration:** each detail modal opens with `LOADING` and fills in; kill
  runs on a worker and refreshes; open-in-workspace.
- **SQL Workspace:** a key press with an empty cache starts one background load
  and does not block; the popup is refreshed when it arrives.
- **Monitoring fallback:** a tick without a Monitoring connection runs on a worker.
- **Flows test** (`tests/ui/test_ui_thread_free.py`, fixture `ui_thread_queries`):
  connect, open every screen and every Administration tab, expand tree nodes,
  select each object type, press the sample buttons, open a detail modal and a
  kill, type in the SQL editor, open Monitoring without a Monitoring connection,
  reconnect, quit. Assert the hook list and `LatentConnection.main_thread_calls()`
  are empty.
- **Slow link** (extend `test_slow_link.py`, 0.3 s per statement): the same flows
  produce no `UI stall started` in `app.log` (excluding the test's own teardown if
  still needed).

## 9. Risks

| Risk | Handling |
|---|---|
| Hidden UI-thread queries the scan missed | The detector reports them at run time; the flows test covers the main paths; `app.log` shows the rest on the first real runs |
| The UI connection now has several workers waiting on its guard (user clicks fast) | `key` latest-wins and `checkpoint()` drop stale loads at the next statement |
| A load finishes after the user left (modal closed, node removed) | `is_attached` and token checks in `BackgroundLoad`; handlers also check the selection |
| Single-connection mode waits on a running Workspace statement | Accepted; the loading text names the wait |
| Retire thread closes a connection a tick still uses | `close()` waits on the guard on the worker; the stopped sampler ignores errors |
| Many small edits across big files (`administration.py` 4,300 lines) | One screen per task, run tests after each; no behavior change beyond "loading, then data" |
| Autocomplete shows fewer items for the first moments | Keywords and known objects still show; the popup refreshes on arrival |

## Decisions

1. **Detector in `log_sql`**, main thread = UI thread, `WARNING` plus a test hook.
2. **Extend `BackgroundLoad`** (keys, `use="ui"`, `checkpoint()`, `role`); keep
   `_start_load` for Administration views.
3. **Interactive reads use the UI connection, background reads the Monitoring
   connection.** The UI connection has no UI-thread user after this spec.
4. **Cancel at statement boundaries** (`checkpoint()`), not by killing the
   statement.
5. **Retire thread** for sampler and supervisor stop and for closing the old set.
6. **Autocomplete never waits**: it answers from what it has and refreshes.
7. **ADR-0029** records the rule "the UI thread sends no statement".

## Open Questions

(None. Answered 2026-12-06.)

1. Single-connection mode: a load waits for the Workspace statement and shows
   "Loading..." naming the wait: **approved**.
2. Detail modals open at once with a loading line: **approved**.
