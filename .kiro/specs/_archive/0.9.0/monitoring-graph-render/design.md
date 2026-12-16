# Monitoring Graph Render Design

Status: **Done, 2026-12-07.**
Requirements: `.kiro/specs/_archive/0.9.0/monitoring-graph-render/requirements.md`.

## Cause (from the code; to be confirmed by task 1)

Everything is in `src/mydba_tui/ui/screens/monitoring.py`.

1. `MonitoringScreen.on_mount` and `on_screen_resume` call `redraw()`, which
   calls `refresh_from` on **every** sub view, including the tabs that are not
   shown.
2. `MetricGraph.render_series` reads `self.size` at that moment. On the first
   open the widgets have not been laid out yet, and hidden tabs have no size,
   so the minimums win (`width >= 20`, `height >= 3`): a small chart in the top
   left corner of a big box.
3. Nothing draws a graph again when its size becomes real. The next draw is
   the next sampler tick (`on_sampled`, 5 s by default), which only draws if
   the screen is visible. That is the "few seconds" the user sees on first
   open. For a tab that was hidden at the last tick, the same wait happens when
   it is selected, because switching tabs does not redraw it.
4. `ReplicationMonView._render_lag` has the same issue (`self.size.width` at
   draw time, fixed height 6).

## Decision: Draw When the Size Is Known, Redraw When It Changes

Do not guess a size and do not wait for a tick. Keep the last drawing request
in the widget and draw it whenever the widget gets a real size.

### `MetricGraph`

- `render_series(...)` stores its arguments in `self._last` (the title, series,
  unit, colour, interval, window).
- If `self.size.width == 0` or `self.size.height == 0` (not laid out, or the
  tab is hidden), it sets only the border title and returns without drawing.
  The minimums (`20` and `3`) remain as a guard for very small boxes, but no
  longer decide the size of a box that has none yet.
- New handler `on_resize(self, event)`: if `self._last` is set, call the same
  drawing code with the stored arguments. Textual sends a resize when the
  widget is first laid out, when its tab becomes visible (it goes from no size
  to a size), and when the terminal changes. This covers all three cases with
  no hook on tab changes.
- Drawing never changes the widget's own size (height is `100%` of its grid
  cell), so a resize cannot trigger itself.
- The "collecting…" text is stored the same way and shown as before.

### `ReplicationMonView`

- Store the last lag series (`self._lag_series` already exists).
- Skip the chart while `self.size.width == 0`; add `on_resize` that calls
  `_render_lag(self._lag_series)` again.

### What Does Not Change

- The sampler, the history, the interval, and `redraw()` are untouched. The
  redraw on mount can stay: with the guard it now only stores the data.
- No statement is sent; the redraw uses the data already in memory.

## Logging (requirement 3)

Use the existing `mydba.nav` logger conventions (`logging/nav.py`). Add one
`DEBUG` line per graph draw in `render_series`:
`Graph draw: id=<widget id> size=WxH points=N ms=<float>`, and one line when a
draw is skipped because the size is zero (`Graph skipped: id=... size=0x0`).
These lines are only built when the logger is at `DEBUG` (one level check, as
in `log_tab_shown`). The helper goes in `logging/nav.py` as `log_graph_draw`.

Task 1 uses these lines, plus the existing `Tab shown` line, to measure the
time from tab shown to the first draw at full size, before and after the fix,
for each sub tab.

## Risks

- **The hypothesis is wrong.** If the first full size draw is late for another
  reason (for example the data arrives late), the log lines from task 1 show
  it, and this design is revised before the fix is written. Nothing is changed
  in the code except the log lines until then.
- **Resize storm.** Resizing the terminal sends many resize events; each draws
  four small graphs from memory. The cost is the same as one tick for each
  event; acceptable. If the stall watchdog reports a stall, coalesce with
  `call_after_refresh`.
- **Stale draw.** A resize draws the stored arguments, which may be older than
  the sampler's history by up to one interval. The next tick replaces them.
  Acceptable and invisible at 5 s.

## Test Approach

- Unit test of `MetricGraph` with the Textual pilot in a small test app:
  a draw while the size is zero draws nothing and keeps the arguments; after
  the widget gets a size, a resize draws a chart as wide as the box.
- Test that a hidden tab's graphs draw at full size as soon as the tab is
  selected, with no sampler tick in between (no sleep: wait with `pilot.pause`).
- Test `ReplicationMonView` the same way for the lag chart.
- No timing assertions in the unit tests (see the project note on timing tests
  that flake under suite load). The time measurement is done by hand from
  `app.log` and recorded in the spec.

## Decisions

1. Draw when the size is known and redraw on resize, instead of redrawing on
   every tab change or guessing a size.
2. No change to sampling, history or intervals.
3. The measurement is done before the fix and after, from `app.log` at `DEBUG`.
4. Result (2026-12-07): the user ran the app after the fix and the graphs show at
   full size at once. Before and after timings were not recorded; the
   hypothesis was accepted on that visual confirmation.
