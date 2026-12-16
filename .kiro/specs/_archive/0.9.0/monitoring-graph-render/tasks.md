# Monitoring Graph Render Tasks

Status: **Done, 2026-12-07.**

Requirements: `.kiro/specs/_archive/0.9.0/monitoring-graph-render/requirements.md` (approved 2026-12-07).
Design: `.kiro/specs/_archive/0.9.0/monitoring-graph-render/design.md` (approved 2026-12-07).

Order: log lines and measurement first (to confirm the cause before any fix),
then the fix, then tests and the quality gates. The user tests in the real app;
the docs close-out and the commit message come after the user confirms.

## 1. Measure the cause

- [x] 1.1 `logging/nav.py`: add `log_graph_draw` (DEBUG, built only when the
  logger is at DEBUG): `Graph draw: id=<id> size=WxH points=N ms=<float>`, and
  `Graph skipped: id=<id> size=0x0`. Call it from `MetricGraph.render_series`
  (draw lines only; no behaviour change yet).
- [x] 1.2 (skipped, see 5.1) **User step:** run `mydba --log-level DEBUG`, open Monitoring, select
  each sub tab (Overview, InnoDB, Throughput, Locks, Replication), and send or
  keep `app.log`. Record in `design.md` (Decisions) the time from `Tab shown` to
  the first draw at full size for each sub tab, before the fix. If the numbers
  do not match the design's cause, stop and revise the design first.

## 2. The fix

- [x] 2.1 `MetricGraph`: store the last draw arguments; when the widget has no
  size (width or height 0) set only the border title, log "skipped", and
  return; add `on_resize` that redraws from the stored arguments.
- [x] 2.2 `ReplicationMonView`: skip the lag chart while `self.size.width == 0`;
  add `on_resize` that calls `_render_lag(self._lag_series)`.
- [x] 2.3 Confirm nothing sends a statement or changes the sampler, history or
  interval (code read), and that `redraw()` on mount still works (it only
  stores the data now).

## 3. Tests

- [x] 3.1 `tests/ui/`: a draw while the size is zero draws nothing and keeps
  the arguments; after the widget gets a size, a resize draws a chart as wide
  as the box.
- [x] 3.2 `tests/ui/`: a graph in a hidden tab draws at full size as soon as the
  tab is selected, with no sampler tick in between (`pilot.pause`, no sleeps,
  no timing assertions).
- [x] 3.3 `tests/ui/`: `ReplicationMonView` lag chart, same two checks.
- [x] 3.4 Existing Monitoring tests (`test_monitoring.py`,
  `test_monitoring_fallback.py`) pass unchanged.

## 4. Quality gates

- [x] 4.1 `make format lint typecheck test` all pass.

## 5. Close-out (after the user has tested in the real app)

- [x] 5.1 (replaced by the user's check in the real app: graphs show at full size at once; no timings recorded) **User step:** repeat the `app.log` measurement after the fix and
  record the before and after times per sub tab in `design.md` (Decisions).
- [x] 5.2 Docs: `docs/10-monitoring.md`, `docs/09-rendering.md` if it describes
  the graphs, `ROADMAP.md`, `CHANGELOG.md` (`[Unreleased]`),
  `docs/21-project-status.md` (backlog row 8a done, Completed Specs, test
  count, Active Spec cleared). Mark this file `Status: Done, <date>`.
- [x] 5.3 One commit message for code and docs.
