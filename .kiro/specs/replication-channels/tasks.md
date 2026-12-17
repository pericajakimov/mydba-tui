# Replication Channels Tasks

Status: **Done 2026-12-16** (built, tested and confirmed by the user in the real app; requirements and design approved 2026-12-16).
Requirements: `.kiro/specs/replication-channels/requirements.md`. Design:
`.kiro/specs/replication-channels/design.md` (section numbers below refer to it).

Each build task ends with its tests passing. `make format lint typecheck test` runs at the end of
every task from 3 on. The agent never runs `make run`; the user tries the app in task 12.

Rules while building (project notes): attribute names on screens do not collide with Textual's
(`_running`, `_loading` ...; grep first, prefix new ones with `_rp_`); no `on_*` handler in a
mixin; no import of `mydba_tui.logging` from `config/`; the UI thread sends no statement;
tests mount the real view with `run_test` (no async plugin); timing tests must not assert on
elapsed time; all SQL read-only. `make format` also reformats Markdown code blocks: after it
runs, check `git status` and revert unrelated `.md` changes.

**Confidentiality:** no customer, profile or server name in any spec, doc, test, help text,
code comment or commit message. Tests use fake rows. The real check (task 12) is read-only.

## Build

- [x] 1. **Formats.** `utils/format.py`: `format_age` (`45s`, `12m 05s`, `3h 20m`, `5d 4h`,
      empty for `None`) and `format_rate` (`12 MB/s`), section 8.4. Move the older
      `_format_bytes` copy of `administration.py` to `format_bytes` if the output is the same.
      Tests `tests/utils/test_format.py`: the edges (0, 59, 60, 3599, 3600, 86399, 86400,
      negative, `None`, large bytes).
- [x] 2. **Shared page helper.** Move `_Page`, `Styled`, the rule and the cell types from
      `ui/schema_view.py` to `ui/info_page.py` as `InfoPage(label_width)` (section 8.1);
      `schema_view` imports it. No output change: the existing schema page tests pass
      unchanged.
- [x] 3. **Data model and legacy names.** `services/replication.py`: the new fields at the end
      of `ReplicaChannel` with defaults, `WorkerStatus`, `Transaction`, `FilterRule`,
      `ReplicationClient`, `ReplicationInfo.clients`; remove `ReplicaRow` and the union
      `GtidInfo.retrieved`; `_LEGACY_NAMES` in `_get` (section 5.2). The `scope` argument and
      the `variables` parameter of the Monitoring caller stay until task 10. Tests in
      `tests/services/test_replication.py`: old column names read, new names win, existing
      tests green.
- [x] 4. **Statements and channel reader.** `sql/admin/replication_channels.sql`,
      `replication_channels_legacy.sql`, `replication_workers.sql`, `replication_filters.sql`
      (header comment as the other files: what it returns, called from, columns in order).
      Run each against the local server with the `mysql` client (read-only) and check the
      column order. Reader: merge by channel name, at most 8 workers per channel with errors
      and busy first, filters only when a `Replicate_*` value is set, `ReplicationFeatures`
      with the 1054/1146 fallback remembered per connection set (section 5.3), the
      "no detail on this server" note. The old busy-workers statement is removed. Tests:
      several channels in one result, none, `NULL` lag, a failing worker, missing table,
      legacy form, no filters statement without a `Replicate_*` value, statement counts of
      section 3.
- [x] 5. **Clients.** `sql/admin/replication_clients.sql`, `replication_client_status.sql`;
      `services/replication_clients.py`: rows, `kind`, `encrypted` from `Ssl_version`
      (`None` when the status was not read), compression, bytes, the unique-host match with
      `SHOW REPLICAS` (read only when there is a client), the bytes rate helper (section 6).
      The `SHOW REPLICAS` read leaves `_fetch_primary`. Thread ids are converted with `int()`
      before they go into the statement. Tests `tests/services/test_replication_clients.py`
      (R11.4a): none (one statement), one with status (two), the match and the ambiguous cases,
      empty host, socket, `GTID` and `position`, `TLSv1.3` and empty, `zstd`, `zlib`, a
      failing status statement (unknown, not "no"), rate first load / second load / counter
      reset / client gone.
- [x] 6. **Findings and verdict.** `services/replication_findings.py`: the rules and constants
      of section 7 (`BACKLOG_WARN_BYTES` 512 MB, `RELAY_SPACE_WARN_BYTES` 4 GB, lag limit plus
      delay), `compute_verdict` moved here with the several-channel wording and `PRIMARY — N
      replication clients`; keep `compute_verdict` importable from `services.replication`
      until task 9. Tests `tests/services/test_replication_findings.py`: each rule, delayed
      channel inside and beyond its delay, many channels, wording for one channel unchanged,
      the 20-line cut, local hosts never flagged, unknown encryption never flagged.
- [x] 7. **Multi-line chart.** `renderers/chart.py`: `ChartLine`, `render_multi_timeseries`
      (markup, gaps for `None`, shared-cell rule, palette of theme variables, marker cycling),
      section 10.2. Tests `tests/renderers/test_chart.py`: one line equals the old chart's
      cells, two lines, a shared cell takes the higher value, equal lines take the first, a
      gap is not joined, the palette cycles after five lines, the y floor.
- [x] 8. **Page builder.** `ui/replication_page.py` (section 8 and 9): banner, findings block,
      summary table, channel blocks with the workers table, Replication Clients block,
      Binary Logs, GTID with `gtid_entries` (one entry per line, same indent, tags, wrap),
      Galera; markup and copy text from one `InfoPage`; theme variables only; readable time and
      bytes with the plain numbers in the copy. Tests `tests/ui/test_replication_page.py`:
      summary and blocks for two channels, no channel, GTID lines (one UUID per line, equal
      indent, tag, wrap, empty, per channel), clients table, copy text, no hard-coded colour
      names.
- [x] 9. **View.** `ui/screens/administration.py` `ReplicationView`: use the page builder and
      the new reader; per-channel `_lag_history` (cap, gaps, cleared on reconnect), per-channel
      trend, `_client_bytes`, the legend `Static`, the chart drawn from stored arguments and
      skipped while the width is 0, redrawn in `on_resize` with `log_graph_draw` (section 10.3).
      Check `InnoDbStatusView` for the same fault and fix it the same way if it shows it.
      Keys, live updates, interval, copy and the focus frame do not change. Tests
      `tests/ui/test_replication_view.py`: two channels, the chart is drawn at full width in a
      hidden tab after the tab is shown (the pattern of `test_monitoring_graph_render.py`),
      history per channel, reconnect clears it, copy text, no statement on the UI thread.
- [x] 10. **Remove the Monitoring parts** (section 12): `ReplicationMonView` and its tab, the
      sampler read and the three history fields, `scope`/`variables` of `fetch_replication`,
      `help/monitoring/replication.md` and the links to it, the affected tests. Tests: Monitoring
      has no Replication tab, the sampler records no replication, the tick statement count for a
      server with channels is one less, help coverage tests pass.
- [x] 11. **Help and docs** (section 16): rewrite `help/administration/replication.md`; update
      `monitoring/panel`, `guides/read-replication-lag`, `docs/administration.md`,
      `docs/monitoring.md`, `docs/architecture.md`, `docs/key-reference.md` if needed,
      `README.md`, `ROADMAP.md` (status, test count), `CHANGELOG.md`, the decision log. The
      docs are aligned when the user has confirmed the feature (workflow rule), so this task is
      prepared after task 12 and done before the commit message.
- [x] 12. **Real check by the user** (read-only): open the Replication tab on a server with two
      channels and on one with binlog clients; check the summary, the graph at full size from the
      first draw, one line per channel, the GTID lines, the clients (host, user, streaming,
      open time, encryption, compression, bytes, rate, replica mark), the findings, copy and
      save, light and dark theme, and an account without `PROCESS` (design section 14, risk 2).
      The agent writes the measured statement counts and times into design section 13.
      Done: the user tried the tab in the real app and confirmed it ("all good"). The agent
      has no access to the user's servers: design section 13 has the statement counts from the
      code and its tests, and says that times were not measured.

## Amendment 1 tasks (approved, build started)

Requirements "Amendment 1" and design section 18. They come **before** tasks 11 and 12 below
(the docs close-out describes the final tab, so it waits for these).

- [x] 13. **Samples and the sample chart** (18.1, 18.2). `Sample(time, lags)` history capped at
      1000 in the view; `render_sample_chart` in `renderers/chart.py` (one dot per sample, labels
      from timestamps and `~`, equal lines drawn apart by text row, a `spread` flag); remove the
      interleave and the fixed window (`render_multi_timeseries`, `_lag_window`,
      `_LAG_WINDOW_SECONDS`). `render_timeseries` and the Monitoring graphs are not touched.
      Heights and floor of requirements A5: General graph 12 rows, channel graphs 8 rows, axis
      floor 3 s (constants `GENERAL_HEIGHT`, `CHANNEL_HEIGHT`, `Y_FLOOR` in
      `ui/replication_graph.py`); the spread rule stays in one function (fallback A2.5).
      Tests: the cases of design 18.8 for the chart (no gaps at 5, 30 and 60 s, more and fewer
      samples than columns, labels, `~`, spread for 2, 3 and many lines, the top row, a `None`
      gap, a single line unchanged); the old interleave tests are removed.
- [x] 14. **Page split** (18.5). `render_general` and `render_channel` in `ui/replication_page.py`;
      `replication_copy_text` from the same functions (General, then the channels). Tests: each
      entry point, the copy equals the tabs, titles in the channel colour.
- [x] 15. **Sub-tabs** (18.3, 18.4). `ReplicationView` as a `Vertical` with the banner, the status
      line and a `TabbedContent`; the General pane and one pane per channel (`repl-ch-<palette
      index>`), `_sync_tabs` (add, remove, update in place, keep the active tab and the scroll),
      the channel graph, the label colour, the spread note under the legend, `_ChartStatic`
      for every chart, keys from any pane, the focus frame, `help_topic` per pane. Tests: design
      18.8 (tabs, add and remove while another tab is active, labels and colours, keys,
      copy, hidden channel tab drawn at full width when shown).
- [x] 16. **Help topic** `administration/replication-channel` (18.6) and the topic wiring; the
      help coverage tests pass. The text of `administration/replication` is rewritten in task 11.

- [x] 17. **Fallback for equal lines** (requirements A2.5, design 18.2). `_spread_lines` is replaced
      by `_cell_owner` in `renderers/chart.py`: of equal lines only the first in legend order is
      visible, every line at its true y; the `spread` flag, `SPREAD_NOTE` and `#repl-spread` are
      removed. Braille look accepted (decision 7). Tests: the spread tests are replaced by the
      fallback tests.
## Amendment 2 tasks (approved, build started)

Requirements "Amendment 2" (A6 to A8) and design section 19. They come before tasks 11 and 12.

- [x] 18. **Fixed window and placement by time** (19.1, 19.2): window from width and interval,
      recomputed only on resize and interval change; fixed labels (`-8m 20s`, `now`, no `~`);
      samples placed by time, joined up to 1.5 intervals, newest wins in a column. Tests of 19.4.
- [x] 19. **One height and the round y axis** (19.3): `GRAPH_HEIGHT = 10`, `Y_STEP = 40` for the
      General and the channel graphs. Tests of 19.4.
- [x] 20. Update or remove the tests of the replaced behaviour (the `~` mark, the growing window,
      12 and 8 rows, the 3 s floor) and say which.

## Done when

- `make format lint typecheck test` pass; the test count is in `ROADMAP.md`.
- The user has confirmed the tab in the real app (task 12), then the docs are aligned (task 11)
  and one commit message is given. The spec is archived with the 0.10.0 release, not now.
