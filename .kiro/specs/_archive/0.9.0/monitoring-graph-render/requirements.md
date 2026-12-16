# Monitoring Graph Render Requirements

Status: **Done, 2026-12-07.** (Story 3 timings not recorded; confirmed by the user in the app.)

## Goal

After the user selects a Monitoring sub tab, the graphs first appear small, in
the top left corner, and only after a few seconds grow to full size. The graphs
should appear at full size at once.

## Findings (checked in the code on 2026-12-07; not yet measured)

- `MetricGraph.render_series` in `src/mydba_tui/ui/screens/monitoring.py` takes
  the chart size from `self.size` at the moment it draws:
  `width = max(self.size.width - 2, 20)` and
  `height = max(self.size.height - 4, 3)`.
- The sampler fills a shared history and the screen asks every sub tab to draw
  (`refresh_from`) on each tick, including tabs that are hidden. A hidden or
  not yet laid out widget reports a size of 0 or a stale size, so the minimums
  (20 wide, 3 high) win and the chart is drawn small.
- Nothing redraws a graph when its size changes or when its tab is shown. The
  graph stays small until the next sampler tick (the interval, 5 s by default)
  draws it again with the real size. This matches the report: "a few seconds".
- This is a hypothesis. The first task of the spec is to confirm it with
  `app.log` (tab shown time, widget size at draw time, time of the first full
  size draw).

## User Stories and Acceptance Criteria

### 1. Full size at once
As a DBA, I want each Monitoring sub tab to show its graphs at full size the
moment I select it, so that I do not wait for the next sample.

- WHEN a sub tab is shown THEN the system SHALL draw every graph with the real
  size of its box, in the same frame the tab becomes visible or within one
  redraw.
- WHEN the terminal or the box is resized THEN the graphs SHALL be redrawn for
  the new size without waiting for a sampler tick.
- WHEN the sampler has no data yet THEN the box SHALL show its "collecting"
  text, centred or at least not misleading, and the box SHALL still have its
  full size.

### 2. No extra load
- The fix SHALL redraw from the history already in memory. It SHALL NOT send a
  statement, start a sample, or change the sampling interval.
- The UI thread SHALL not stall: drawing four graphs stays within the existing
  stall watchdog limits.

### 3. Measured
As a maintainer, I want evidence of the cause and of the fix.

- The spec SHALL record, from `app.log`, the delay before and after the change
  for each sub tab (Overview, InnoDB, Throughput, Locks, Replication).
- Draw timing and widget size at draw time SHALL be logged at debug level.

## Out of Scope

- Changes to the graph look, colours, time window or the data sampled.
- The speed of sampling (see `remote-connection-speed`).

## Open Questions

1. If the hypothesis is wrong (for example the delay is data loading), the
   design will say so and this spec's stories 1 and 2 are adjusted before any
   code is written.
