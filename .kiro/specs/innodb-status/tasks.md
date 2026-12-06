# InnoDB Status Tasks

Status: Done, 2026-11-29

Spec: `requirements.md` (R1 to R9 are its stories 1 to 9), `design.md`.

Execution plan: Kiro implements tasks 1 to 7 in one run, ticking each box as it
finishes, then runs `make format lint typecheck test` (everything in `make all`
except `run`, which is interactive). You then run `make all` once and test the
tab in the real app (task 8 is your real-server check, with Kiro recording the
findings). After you confirm, Kiro does task 9 (docs) and proposes one commit
message. If task 5 or 6 turns out larger than expected, Kiro stops at that
boundary and reports instead of pushing on.

Use the Makefile for everything: `make lint`, `make typecheck`, `make test`,
`make all`. Do not call the venv tools directly.

Server targets are MDBA-0024: MySQL 8.0, 8.4, 9.7+ with Percona and Aurora
first-class. Do not add MySQL 5.7 or MariaDB specific code.

- [x] 1. SQL file and service skeleton (R2, R3, R7)
  - Add `src/mydba_tui/sql/admin/innodb_trx_summary.sql` (design: Service > SQL
    item 2) with the repo's header-comment style.
  - Create `services/innodb_status.py` with the dataclasses, constants
    (`HLL_WARN`, `HLL_ERROR`, `TRX_AGE_WARN_SECONDS`, `TRX_AGE_ERROR_SECONDS`),
    `_str`/`_int` helpers, `_reason(exc)`, and `threshold_level`.
  - Done when: module imports, `ruff` and `mypy` pass, `load_sql` returns the
    tagged statement.
  - Test: `tests/services/test_innodb_status.py` starts with `threshold_level`
    boundaries and the SQL file load test (tag present, header stripped).

- [x] 2. Status text parsers (R2, R4)
  - Implement pure functions `parse_deadlock`, `parse_history_list_length`,
    `split_deadlock_blocks`.
  - Done when: they never raise on any input, including empty and truncated
    text, and old-format timestamps yield an empty timestamp with raw text
    kept.
  - Test: samples for MySQL 8.0 and 8.4/9.x layouts, no-deadlock text, truncated
    section, garbage, two-transaction statement blocks. Capture real samples
    from a server where possible.

- [x] 3. Fetch orchestration (R2, R3, R4, R7, R8)
  - Implement `fetch_innodb_status(connection)` with the four statements, one
    `SHOW ENGINE INNODB STATUS` per refresh shared by the deadlock parser and
    HLL fallback, per-source `try/except`, `log_sql(..., "administration.innodb_status")`
    in `finally`, cursors closed in `finally`.
  - Done when: it never raises, and each source failure only affects its own
    part.
  - Test (fake connection routing by SQL substring): all fine; metrics empty
    then HLL from status text; PROCESS error (1227) on trx and status text with
    HLL from metrics still present; `lock_deadlocks` missing; each source
    raising independently.

- [x] 4. Verdict (R1, R2, R3)
  - Implement `Verdict` and `compute_verdict` with the precedence in the
    design.
  - Done when: healthy, warn (HLL, lock wait, old transaction), error, and
    privilege-limited cases return the expected level and text.
  - Test: one case per branch.

- [x] 5. View, tab registration, and rendering (R1, R2, R3, R4, R5, R8)
  - Move `ReplicationView._kv_block` to a module-level `_kv_block` and make the
    static method delegate (no behavior change).
  - Add `_render_hll_chart` next to `_render_lag_chart` (check the
    `render_timeseries` unit argument and choose the y floor).
  - Add `InnoDbStatusView` (banner, status line, chart, body, bindings R/L/I/D/Enter,
    fetch guard, cache on re-entry, HLL sample cap, live timer active-tab guard).
  - Register the "InnoDB Status" tab between Metadata Locks and Users and wire
    `refresh_data()` in `on_tabbed_content_tab_activated`.
  - `D`/`Enter` show a notice for now ("Deadlock detail comes in the next task")
    or are wired in task 6 if done together.
  - Done when: the tab shows a loaded summary against a real server, `R`
    refreshes, `L`/`I` behave like Replication, nothing auto-polls, and
    re-entering the tab does not query.
  - Test: bindings present, tab order, HLL sample cap, `_kv_block` regression
    check for Replication. Manual: open the tab on MySQL 8.x, a user without
    `PROCESS`, and check the SQL log shows tagged `administration.innodb_status`
    statements.

- [x] 6. Deadlock detail modal (R4)
  - Add `_DeadlockDetailScreen` using `split_deadlock_blocks`, `highlight_mysql`
    for `sql` chunks, escaped plain text otherwise, `Esc` closes.
  - Wire `D`/`Enter`: open the modal when a deadlock exists, otherwise notify
    ("No deadlock recorded." or the stored reason).
  - Done when: a provoked deadlock (two sessions) shows the summary line and
    the full text with highlighted statements.
  - Test: block rendering helper if separated; manual deadlock check.

- [x] 7. Open in SQL Workspace (R6)
  - Add `W` binding and `action_open_in_workspace` that calls
    `workspace.load_query("SHOW ENGINE INNODB STATUS")` and pushes the
    workspace screen, with the same error handling as `ProcessListView`.
  - Done when: an empty editor is replaced and a non-empty editor is appended,
    untagged statement.
  - Test: binding present; manual check of both editor cases.

- [x] 8. Real-server verification (R8)
  - Verify on MySQL 8.0 and 8.4 at minimum, plus 9.x, Percona, and Aurora where
    available: summary, HLL fallback, deadlock text parsing, privilege-limited
    user, counters disabled.
  - Add captured real status-text samples to the parser tests.
  - Record findings (formats that differ, anything unavailable on Aurora) in
    `design.md` under Decisions, and as a note in `docs/21-project-status.md`
    if a new open question arises.
  - Done when: each target has been checked or explicitly marked "not
    verified" in the spec.
  - Result: user tested against a real server (MySQL 8.x) and confirmed it
    works. Percona, Aurora, and 9.x were not separately verified and real
    captured status-text samples were not added to the tests.

- [x] 9. Documentation close-out (R9)
  - Update `docs/07-administration.md` (InnoDB Status section: tab, keys,
    thresholds, sources, degradation, tab list), `README.md`, `ROADMAP.md`,
    `CHANGELOG.md` (Unreleased > Added), and `docs/21-project-status.md`
    (Administration "Done", spec moved to Completed Specs, Active Spec set to
    "None").
  - Mark this file `Status: Done, <date>`.
  - Run `make lint`, `make typecheck`, `make test`.
  - Done when: docs match behavior and all gates pass. Kiro then proposes one
    commit message.
