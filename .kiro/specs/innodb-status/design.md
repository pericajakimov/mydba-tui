# InnoDB Status Design

Implements `requirements.md` in this folder. Status: draft, awaiting review.

## Overview

A new Administration tab, "InnoDB Status", placed after "Metadata Locks" and
before "Users". It is a read-only, non-tabular cockpit in the style of the
Replication tab: a health banner, a refresh-status line, a history list length
(HLL) trend graph, and a short structured body with three sections (History
List Length, Active Transactions, Latest Deadlock). A modal shows the full
deadlock text.

Three data sources feed it, each fetched and failed independently:

| Part | Primary source | Fallback |
|---|---|---|
| History list length | `information_schema.innodb_metrics` (`trx_rseg_history_len`) | `History list length N` line in `SHOW ENGINE INNODB STATUS` |
| Active transactions | `information_schema.innodb_trx` (one aggregate query) | none (shown unavailable) |
| Latest deadlock | `LATEST DETECTED DEADLOCK` section of `SHOW ENGINE INNODB STATUS` | raw section text if parsing details fail |
| Deadlocks since startup (context) | `innodb_metrics` `lock_deadlocks` | none (line omitted) |

`SHOW ENGINE INNODB STATUS` is executed once per refresh and its text is shared
by the deadlock parser and the HLL fallback.

## Architecture Fit

Follows `docs/02-architecture.md` layering and the existing Administration
modules:

- **Service** `src/mydba_tui/services/innodb_status.py`: queries, parsing,
  thresholds, verdict. No Textual imports. Same conventions as
  `services/transactions.py` and `services/metadata_locks.py` (`_str`/`_int`
  coercion, `log_sql`, best-effort `try/except`, dataclasses with `slots=True`).
- **SQL** `src/mydba_tui/sql/admin/innodb_trx_summary.sql`, loaded with
  `load_sql` (tagged `/* mydba */`, header comment stripped). One-liners
  (`innodb_metrics` lookups, `SHOW ENGINE INNODB STATUS`) stay inline through
  `tag_sql`, as `services/status.py` and `services/monitoring.py` do.
- **UI** in `src/mydba_tui/ui/screens/administration.py`: `InnoDbStatusView`
  (modeled on `ReplicationView`) and `_DeadlockDetailScreen` (modeled on
  `_TransactionDetailScreen`). Registered in `AdministrationScreen`.
- No new dependencies. No new connection (ADR-0002); fetches run on the UI
  thread exactly like the other tabs, because the shared connection is not
  thread-safe.

### Why not `LiveTableView` or `KeyValueView`

Both are table bases (rows, columns, filter). This tab is a summary with three
heterogeneous sections and nothing to filter, so neither fits. `ReplicationView`
is the existing precedent for a non-table live tab, and the new view follows it.

## Service: `services/innodb_status.py`

### Data model

```python
@dataclass(slots=True)
class HistoryListInfo:
    length: int | None          # None = unavailable
    source: str                 # "innodb_metrics" | "innodb status" | ""
    error: str                  # short reason when length is None

@dataclass(slots=True)
class TrxSummary:
    available: bool
    total: int
    lock_wait: int
    oldest_age_seconds: int     # 0 when total == 0
    oldest_conn_id: int         # 0 when total == 0
    error: str

@dataclass(slots=True)
class DeadlockInfo:
    available: bool             # False = could not read status output
    found: bool                 # True = a deadlock section with content exists
    text: str                   # full raw section (without the dashed header)
    timestamp: str              # first-line timestamp as InnoDB printed it, or ""
    transactions: int           # count of "*** (n) TRANSACTION:" blocks
    rolled_back: int | None     # n from "WE ROLL BACK TRANSACTION (n)"
    total_since_startup: int | None
    error: str

@dataclass(slots=True)
class InnoDbStatus:
    history_list: HistoryListInfo
    transactions: TrxSummary
    deadlock: DeadlockInfo
    fetched_at: float           # time.time(), for the "last refresh" display
```

### Public functions

- `fetch_innodb_status(connection) -> InnoDbStatus`: orchestrates the queries
  below. Never raises; every source failure becomes an `error` string on its
  own part.
- `parse_deadlock(status_text: str) -> DeadlockInfo` (pure): extracts the
  section and its summary fields.
- `parse_history_list_length(status_text: str) -> int | None` (pure).
- `split_deadlock_blocks(text: str) -> list[tuple[str, str]]` (pure): returns
  `("text" | "sql", chunk)` pairs so the modal can highlight statements.
- `threshold_level(value, warn, error) -> "ok" | "warn" | "error"` (pure).
- `compute_verdict(status: InnoDbStatus) -> Verdict` (pure; `Verdict` is
  `(level, text)` with level in `healthy|warn|error|info`).

### Constants (decision: fixed constants, not configurable)

```python
HLL_WARN = 100_000
HLL_ERROR = 1_000_000
TRX_AGE_WARN_SECONDS = 60
TRX_AGE_ERROR_SECONDS = 600
```

### SQL

1. History list length (inline, source `administration.innodb_status`):

   ```sql
   /* mydba */ SELECT COUNT FROM information_schema.innodb_metrics
   WHERE NAME = 'trx_rseg_history_len'
   ```

   The counter must be enabled to return a row. No row, NULL, or an error means
   "try the status-text fallback". The same statement already exists in
   `services/monitoring.py` (`_fetch_history_list_length`, private, tied to its
   Snapshot). It is repeated here rather than imported so the two modules stay
   independent.

2. Transaction summary, `sql/admin/innodb_trx_summary.sql`:

   ```sql
   SELECT
       COUNT(*) AS total,
       COALESCE(SUM(t.trx_state = 'LOCK WAIT'), 0) AS lock_wait,
       TIMESTAMPDIFF(SECOND, MIN(t.trx_started), NOW()) AS oldest_age_seconds,
       (SELECT o.trx_mysql_thread_id
          FROM information_schema.innodb_trx o
         ORDER BY o.trx_started ASC LIMIT 1) AS oldest_conn_id
   FROM information_schema.innodb_trx t
   ```

   One round trip, one row, no per-transaction data pulled. Aggregation in SQL
   keeps it cheap when many transactions are open. `oldest_age_seconds` is NULL
   when there are no transactions and maps to 0.

3. Status text: `/* mydba */ SHOW ENGINE INNODB STATUS`. The result is one row
   `(Type, Name, Status)`; the `Status` column is used. It is decoded with
   `_str` (may arrive as bytes).

4. Deadlock count (best effort, inline):

   ```sql
   /* mydba */ SELECT COUNT FROM information_schema.innodb_metrics
   WHERE NAME = 'lock_deadlocks'
   ```

   No row or an error leaves `total_since_startup = None` and the line is
   omitted from the view.

Every statement is timed and sent through `log_sql(sql, duration,
"administration.innodb_status")`, so it appears in the SQL log (requirement 7).

### Parsing

The status text has headed sections:

```
------------------------
LATEST DETECTED DEADLOCK
------------------------
2026-11-29 10:15:02 140234567890 
*** (1) TRANSACTION:
TRANSACTION 4711, ACTIVE 3 sec starting index read
...
MySQL thread id 12, OS thread handle ..., query id 99 localhost app updating
UPDATE orders SET status = 'x' WHERE id = 1
*** (1) HOLDS THE LOCK(S):
...
*** WE ROLL BACK TRANSACTION (2)
------------
TRANSACTIONS
------------
```

- **Section extraction:** a `re.DOTALL` regex anchored on a dashed line, the
  title `LATEST DETECTED DEADLOCK`, a dashed line, then lazily everything up to
  the next dashed line + all-caps title + dashed line block (or end of text).
  No match means `found = False`, which is the healthy "No deadlock recorded".
- **Timestamp:** the first non-empty line of the section, trimmed of the
  trailing thread handle by matching `^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}`.
  If it does not match (for example the older 6-digit format on a best-effort
  server), `timestamp = ""` and the section text is still shown. No second
  regex is added for old formats (MDBA-0024).
- **Transactions involved:** count of `^\*\*\* \(\d+\) TRANSACTION:` lines.
- **Rolled back:** `WE ROLL BACK TRANSACTION \((\d+)\)`; `None` if absent
  (for example when a different wording is used).
- **History list length fallback:** `History list length (\d+)`.
- **Statement blocks** (`split_deadlock_blocks`): a small line state machine.
  After a line starting with `MySQL thread id`, following lines up to the next
  line starting with `***` are emitted as `"sql"`; everything else is `"text"`.
  If no `MySQL thread id` line exists, the whole text is one `"text"` chunk
  (this is the "practical" limit in requirement 4).

Parsing failures never raise: unexpected format means fewer summary fields and
the raw text is still available (requirement 4, fallback bullet).

### Error handling

- Each source runs in its own `try/except Exception`. An exception becomes a
  short reason string via `_reason(exc)`:
  - MySQL error 1227 or message containing `PROCESS` →
    `"requires the PROCESS privilege"`.
  - Error 1142/1143 (denied on table) → `"access denied"`.
  - Anything else → `str(exc)` truncated to one line (about 120 characters).
- Cursors are always closed in `finally`; SQL is always logged in `finally`.
- `fetch_innodb_status` itself never raises, so the view only needs a guard for
  a missing connection.

### Verdict

`compute_verdict` returns the worst applicable level, first match wins:

1. Any part unavailable for lack of privilege → `info`, "Limited: PROCESS
   privilege required for some data".
2. HLL ≥ `HLL_ERROR`, or oldest transaction ≥ `TRX_AGE_ERROR_SECONDS` →
   `error`, with the specific cause ("History list length very high",
   "Transaction open for 12m").
3. HLL ≥ `HLL_WARN`, or oldest ≥ `TRX_AGE_WARN_SECONDS`, or lock-wait count > 0
   → `warn`, with the specific cause.
4. Otherwise → `healthy`, "InnoDB looks healthy". A deadlock in the past does
   not change the verdict, because the timestamp may be old and InnoDB gives
   no way to tell it is resolved; it is shown in its own section instead.

## UI

### `InnoDbStatusView(Vertical)`

Structure copied from `ReplicationView` (the precedent for a focusable,
non-table live tab):

```
#ist-banner   Static   health verdict, colored (green/yellow/red/cyan)
#ist-status   Static   "● live · every 5s · L to stop · R to refresh" + last refresh time
#ist-chart    Static   HLL trend graph (hidden until a sample exists)
#ist-body     Static   three sections as Rich markup
```

- `can_focus = True`, bordered pane, `border_title` shows focus hints, same CSS
  idea as Replication (accent border while focused).
- **Bindings** (all shown in the footer only while this view is focused):

  | Key | Action | Notes |
  |---|---|---|
  | `R` | `refresh` | `priority=True`, as in other tabs |
  | `L` | `toggle_live` | off by default; fetches immediately when turned on |
  | `I` | `cycle_interval` | uses the shared `_cycle_interval` (persists `refresh_interval`) |
  | `D` | `show_deadlock` | opens the detail modal |
  | `Enter` | `show_deadlock` | same action, `show=False` so the footer lists one entry |
  | `W` | `open_in_workspace` | sends `SHOW ENGINE INNODB STATUS` to the SQL Workspace |

- **Fetch lifecycle**, identical to Replication:
  - `on_mount`: set border title, render the status line, start the timer. No
    fetch on mount.
  - `refresh_data()` (called on tab activation): if `_loaded_once` and a cached
    result exists, re-render from cache (no query); otherwise `action_refresh()`.
  - `_on_refresh_tick`: fetch only if `_live` and `_view_is_active_tab(self)`.
  - `action_refresh`: not-connected message; `_fetching` guard; first load shows
    a loading banner and defers one tick (`set_timer(0.05, ...)`) so it paints;
    later loads use `call_after_refresh`.
  - `_do_fetch`: runs `fetch_innodb_status` on the UI thread, stores the result,
    appends the HLL sample, renders, clears `_fetching`.
- **HLL trend:** `_hll_samples: list[int]`. A sample is appended after every
  successful fetch with a known HLL (manual refreshes included, as Replication
  does for lag). Capped to `window_seconds // interval`, with a 30-minute
  window. Rendered with the shared `renderers.chart.render_timeseries` through
  a small wrapper `_render_hll_chart(...)`, next to `_render_lag_chart`. The y
  ceiling has a floor (for example 100) so a healthy near-zero series reads as
  a baseline instead of collapsing. The unit string for `render_timeseries` is
  `""` or a count label; to be checked against the renderer during
  implementation (task, not a design question).
- **Body rendering:**

  ```
  History List Length
        Value : 12,345   (innodb_metrics)
        Level : ok

  Active Transactions
       Active : 3
    Lock wait : 1
       Oldest : 2m 5s (connection 412)   see the Transactions tab for the list

  Latest Deadlock
     Detected : 2026-11-29 10:15:02
         Involved : 2 transactions, transaction (2) rolled back
        Total : 4 since startup
                Press D or Enter for the full text
  ```

  Labels use the aligned key/value block already used by Replication. Values
  are colored by `threshold_level`. Unavailable parts render as
  `[dim]unavailable: <reason>[/dim]`. All server-derived text passes through
  `rich_escape`.
- `_kv_block` currently lives as a static method on `ReplicationView`. It moves
  to a module-level `_kv_block(rows)` helper, and `ReplicationView._kv_block`
  delegates to it, so both views share it without behavior change.
- **Duration display** reuses `_format_seconds`.
- **Workspace hand-off:** `action_open_in_workspace` gets the `workspace`
  screen the same way `ProcessListView` does and calls
  `workspace.load_query("SHOW ENGINE INNODB STATUS")` then
  `push_screen("workspace")`. `load_query` already replaces an empty editor and
  appends otherwise. The statement is untagged by design: it is user-facing SQL
  the DBA will run themselves.

### `_DeadlockDetailScreen(ModalScreen[None])`

- `Esc` closes. Layout copied from `_TransactionDetailScreen` (`VerticalScroll`
  container, bold title, meta block).
- Meta block: detected timestamp, transactions involved, rolled back, total
  since startup (each omitted if unknown).
- Body: `split_deadlock_blocks(info.text)` rendered in order. `"sql"` chunks go
  through `highlight_mysql` (same helper the transaction detail uses); `"text"`
  chunks are plain `Static` with `markup=False` or escaped, with `*** ...`
  lines styled bold. Long lock descriptions scroll vertically.
- When `found` is False it is not opened; the action notifies "No deadlock
  recorded." instead. When the text is available but `found` is False because
  the status read failed, it notifies the stored reason.

### Registration in `AdministrationScreen`

- `compose`: add `TabPane("InnoDB Status", id="tab-innodb-status")` containing
  `InnoDbStatusView()` between the Metadata Locks and Users panes.
- `on_tabbed_content_tab_activated`: add
  `for ist in pane.walk_children(InnoDbStatusView): ist.refresh_data()` next to
  the Replication loop.
- Imports added for the new service names.

## Compatibility and Graceful Degradation

Targets follow MDBA-0024. Version checks, if any are needed, compare
(major, minor) tuples and never assume a maximum major version.

| Environment | Expected behavior |
|---|---|
| Oracle MySQL 8.0, 8.4, 9.7 and later (incl. 26.x) | First-class. All parts work. HLL from `innodb_metrics`. |
| Percona Server, PXC (all variants) | First-class. Same as MySQL on the matching version. |
| Aurora MySQL (all variants) | First-class target. `SHOW ENGINE INNODB STATUS` and `innodb_trx` are expected to work; Aurora can differ in `innodb_metrics` and status text, so every source degrades to "unavailable" independently. Needs verification on a real Aurora instance (task). |
| MySQL 5.7 and earlier, MariaDB | Best-effort. Not designed or tested for. The same code paths run; anything that cannot be read shows "unavailable". No fallbacks or format variants are added for them. |
| No `PROCESS` privilege | `innodb_trx` and `SHOW ENGINE INNODB STATUS` fail. Banner says limited, parts show the privilege reason. HLL may still show if `innodb_metrics` is readable. |
| Metric counters disabled | HLL falls back to status text; deadlock count omitted. The tool never enables counters (read-only). |

Only a connection that is missing entirely prevents rendering; everything else
renders partially.

## Performance and Risk

- **Cost per refresh:** four statements at most (HLL metric, trx aggregate,
  `SHOW ENGINE INNODB STATUS`, one deadlock-count lookup), all
  metadata or in-memory reads. Not live by default; the shortest live interval
  is 5 s, the same as other tabs. `SHOW ENGINE INNODB STATUS` is what a DBA
  runs by hand anyway; it takes InnoDB internal mutexes briefly and is
  acceptable at these rates.
- **Output size:** InnoDB truncates the status text when it is very large, so
  on servers with extreme lock activity the deadlock section can be cut off.
  The raw-text fallback shows whatever is present. Not detected or corrected.
- **Format drift:** the section layout can differ across versions and forks.
  Parsing is intentionally loose and degrades to raw text. Tests pin samples for
  MySQL 8.0, 8.4, and 9.x layouts (samples to be captured from real servers; Percona and Aurora samples added when available).
- **UI thread blocking:** same accepted limitation as every other tab (single
  connection, see the Replication docstring).
- **Not verified:** exact `render_timeseries` unit handling and the real format
  of status text on Aurora, Percona, and MySQL 9.x. Both are covered by tasks
  (verify against a real server).

## Testing

Follows `tests/services/test_metadata_locks.py` (fake cursor and connection)
and `tests/ui/test_administration.py` (bindings and pure helpers). No new test
tooling.

`tests/services/test_innodb_status.py`:

- `parse_deadlock`: MySQL 8.0 sample, 8.4/9.x sample, one old-format sample
  asserting graceful degradation only (empty timestamp, raw text kept), no deadlock section, truncated section, garbage text.
- `parse_history_list_length`: present, absent.
- `split_deadlock_blocks`: two transactions, statements marked `sql`; no
  `MySQL thread id` line gives one text chunk.
- `threshold_level` at and around each boundary.
- `compute_verdict`: healthy, warn from HLL, warn from lock wait, error from
  old transaction, limited by privilege.
- `fetch_innodb_status` with a fake connection that routes by SQL substring:
  all sources fine; `innodb_metrics` empty then status-text HLL fallback;
  PROCESS error (1227) on trx and status text with HLL still present; deadlock
  count omitted when `lock_deadlocks` is missing; each source raising independently.
- SQL file loads with the `/* mydba */` tag and the header comment stripped
  (extends the pattern in `tests/services/test_sql_loader.py`).

`tests/ui/test_administration.py` additions:

- `InnoDbStatusView` exposes R, L, I, D, W bindings and Enter maps to the
  deadlock action.
- The "InnoDB Status" tab is composed between Metadata Locks and Users.
- `_kv_block` helper output unchanged for Replication (regression guard for the
  move).
- HLL sample cap derived from the interval.

Manual test checklist (server needed), for the tasks phase: provoke a deadlock
with two sessions and confirm the summary and modal; hold a transaction open to
move the oldest-transaction line; run with a user lacking `PROCESS`; run on
Percona and Aurora; check the SQL log shows all tagged statements.

## Documentation Updates (at close-out, per workflow rule)

`docs/07-administration.md` (expand the InnoDB Status section to describe the
tab, keys, thresholds, sources, degradation), `README.md`, `ROADMAP.md`,
`CHANGELOG.md` (Unreleased), `docs/22-project-status.md` (Administration done,
spec moved to Completed). No ADR needed: no architecture-level decision.

## Decisions

| Decision | Reason |
|---|---|
| Deadlock comes from `SHOW ENGINE INNODB STATUS` (requirements Q1: yes) | It is the only place InnoDB exposes the latest deadlock. |
| HLL: `innodb_metrics` first, status text as fallback (Q2: yes) | Cheap and already used by Monitoring; fallback covers disabled counters. |
| Thresholds are fixed constants: HLL 100,000 / 1,000,000, oldest transaction 60 s / 600 s | HLL warn raised to 100,000 in your review edit. Configurability is deferred to `themes-and-config-polish`. Requirement Q3 has no recorded answer; this assumes the recommended "constants". |
| Keep the HLL trend graph (Q4: keep) | Reuses the shared renderer. |
| Tab after Metadata Locks, before Users (Q5: yes) | Matches `docs/07-administration.md`. |
| New view follows `ReplicationView` and duplicates its live-timer and fetch-guard logic instead of extracting a shared base | Refactoring a working, tested view is a separate risk. If a third non-table live tab appears, extract a `LiveSectionView` base then. Only `_kv_block` is shared now. |
| Server targets per MDBA-0024: MySQL 8.0, 8.4, 9.7+ (incl. 26.x), Percona and Aurora first-class; MySQL 5.7 and MariaDB best-effort (2026-11-29) | No MariaDB or 5.7 fallbacks (`Innodb_deadlocks`, old timestamp regex) are built; they degrade to "unavailable". |
| Past deadlocks do not affect the health verdict | InnoDB cannot tell whether the cause is resolved, and the entry may be old. |
| HLL query is repeated rather than imported from `services/monitoring.py` | That helper is private and bound to the Monitoring snapshot. |

## Open Questions

None blocking. Items to confirm during implementation against a real server:
the `render_timeseries` unit argument, and the status text layout on Percona, Aurora, and MySQL 9.x.
