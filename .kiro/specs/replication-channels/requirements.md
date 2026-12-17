# Replication Channels Requirements

Status: **Done 2026-12-16** (built, tested and confirmed by the user in the real app; approved 2026-12-16, draft 4; R6.7 amended by the design). Draft 4 adds R7.6 and R7.7 (graph at full size) and the review decisions. Version 0.10.0 Insight.
Decisions 1 to 8 come from the user's answers on 2026-12-16; draft 2 replaced "Connected
Replicas" with a list from the process list (decision 8, R6); draft 3 names it "Replication
Clients", reads encryption from `Ssl_version`, and makes time and bytes human readable.
Open questions are at the end.

## Goal

Replication has **one place**: the Administration Replication tab. It shows every channel at a
glance, a lag graph with one line per channel, much more detail per channel, findings that name
the channel and the thread that is wrong, GTID sets that can be read, and the clients that read
this server's binary log (replicas, CDC tools, `mysqlbinlog`). The Replication sub-tab of Monitoring is removed.

The tab stays **read-only**: only `SHOW` and `SELECT` statements, nothing that changes
replication. Actions (start, stop, reset, skip) stay in the SQL Workspace.

## Findings (checked in the code on 2026-12-16)

- `fetch_replication` (`services/replication.py`) reads `SHOW REPLICA STATUS` (one row per
  channel) and builds one `ReplicaChannel` each. The Administration view draws them as
  blocks, one after another (`ReplicationView._build_body`, `ui/screens/administration.py`).
- `compute_verdict` names only the first broken channel. Lag is the worst of all channels.
- The Administration lag graph keeps one series (the worst lag) and every channel block shows
  the same trend arrow taken from it. `_render_lag_chart` calls `render_timeseries`
  (`renderers/chart.py`), which draws one series in one colour; a braille cell cannot hold two
  colours.
- The Monitoring Replication sub-tab (`ReplicationMonView`, `ui/screens/monitoring.py`) is a
  second, smaller copy: the sampler (`services/monitoring_sampler.py`) reads the replica
  channels each tick (`_reads_replication`, `MonitoringHistory.lag_series`,
  `replication`, `replication_error`) and the sub-tab draws a compact body and the lag chart.
  Help topic `monitoring/replication`, tests in `tests/ui/test_monitoring.py`,
  `tests/ui/test_monitoring_graph_render.py` and `tests/services/test_monitoring_sampler.py`
  and links in `monitoring/panel` and `guides/read-replication-lag` belong to it.
- The GTID block (`_build_body`) puts the indent only before the first line of each set. MySQL
  returns the sets as `uuid:ranges,\nuuid:ranges`, so every later line starts at column 0 and the
  UUIDs do not line up (the user's screenshot). The "Retrieved" set is the union of all
  channels joined in one text, so a UUID cannot be tied to a channel.
- The block titles are plain `bold cyan` markup with no rule above them and no theme
  variables, unlike the schema page (`schema-details`).
- `SHOW REPLICAS` is read in `_fetch_primary` and drawn as "Connected Replicas": one line
  `server_id host:port`. The verdict uses its count. Server detection
  (`server/detection.py`) uses `SHOW REPLICAS` only as a fallback to decide the role; its
  normal path (`sql/server/detection.sql`) reads `performance_schema.threads` already.
  The statement lists only MySQL replicas that register themselves (`Server_Id`, `Host`,
  `Port`, source id, replica UUID; `Host` is empty unless the replica sets `report_host`).
  Every other client that reads the binlog (`mysqlbinlog --read-from-remote-server`,
  Debezium, Maxwell, other CDC tools) is missing from it.
- Checked on a local MySQL 8.4.10 (read-only `SELECT`s, no binlog client was connected, so a
  real streaming row was not seen): `performance_schema.threads` has `PROCESSLIST_USER`,
  `PROCESSLIST_HOST` (without the port), `PROCESSLIST_COMMAND`, `PROCESSLIST_TIME`,
  `PROCESSLIST_STATE` and `CONNECTION_TYPE` (`Socket` for a socket connection; `SSL/TLS` for an
  encrypted TCP connection and `TCP/IP` for a plain one are from the MySQL manual, not seen
  here). `performance_schema.status_by_thread` has the per-connection `Compression` (ON/OFF),
  `Compression_algorithm`, `Ssl_version`, `Ssl_cipher`, `Bytes_sent` and `Bytes_received`.
  `performance_schema.processlist` (8.0.22 and later) has the same columns under shorter names
  with the port in `HOST`.
- Not read today: `performance_schema.replication_connection_status`,
  `replication_applier_status_by_coordinator`, `replication_applier_status_by_worker` (only a
  busy count), `replication_applier_configuration`; and the `SHOW REPLICA STATUS` columns
  `Source_UUID`, `Source_Server_Id`, `Source_User`, `SQL_Delay`, `SQL_Remaining_Delay`,
  `Replica_SQL_Running_State`, `Last_IO_Error_Timestamp`, `Last_SQL_Error_Timestamp`, the
  `Replicate_*` filters, SSL columns, connect retry settings.

## Decisions

1. **One place.** Replication lives in Administration. The Monitoring Replication sub-tab is
   removed with everything that only served it (sampler read, history fields, help topic, tests,
   doc and help links). The other Monitoring sub-tabs are not changed.
2. **Summary table first.** One row per channel at the top (state, lag and trend, source,
   delay, worker state, last error), then a detail block per channel.
3. **One graph, one line per channel.** A legend names each channel and its colour. The line
   colours come from theme variables, so the graph works on the light and the dark theme.
4. **All the extra detail** listed in R3 is included.
5. **Findings that name things** (R4): the channel and the thread, not a count.
6. **GTID sets are read per channel**, one UUID range per line, left-aligned (R5).
7. **Same look as the schema page**: coloured block titles with a thin rule above, findings
   with a warning-coloured title and no findings with a success-coloured title, theme variables only.
8. **Connected clients come from the process list, not from `SHOW REPLICAS`** (user's decision,
   2026-12-16): every connection whose command starts with `Binlog` is listed, so
   `mysqlbinlog` streaming, Debezium and other CDC tools show next to the MySQL replicas
   (R6). The block is named "Replication Clients" (user's choice).
9. **Read-only and no real names.** Tests use fake rows. Spec, docs, tests and commit
   messages name no customer, profile or server.

## Requirements

### R1. One place for replication

- R1.1 The Monitoring Replication sub-tab, its help topic `monitoring/replication`, and the
  sampler's replication read are removed. `MonitoringHistory` loses `replication`,
  `replication_error` and `lag_series`.
- R1.2 A Monitoring tick sends no replication statement any more (the tick statement count
  stays as measured in `remote-connection-speed` or goes down; the design states it).
- R1.3 Links to the removed topic are changed to `administration/replication`
  (`monitoring/panel`, `guides/read-replication-lag`). The help tests pass.
- R1.4 `docs/monitoring.md` and the key reference no longer mention the sub-tab.

### R2. Summary and layout

- R2.1 A summary table at the top, one row per channel (`''` shown as `(default)`): channel,
  state of the IO thread and the SQL thread (coloured), lag in seconds with a trend arrow
  **of that channel**, source `host:port`, delay, applier workers (busy of configured), and the
  last error (short, with errno). Numbers right-aligned (`grid-alignment`).
- R2.2 Below it, one detail block per channel, in the order of the table.
- R2.3 The banner verdict covers all channels: how many are healthy, how many broken or
  lagging, and names the worst one. A server with one channel keeps today's wording.
- R2.4 A server with no channel shows the other sections as today (binary logs, connected
  replicas, GTID, Galera/PXC) and the "no replication configured" line.

### R3. Detail per channel

Shown in the channel block, only where the server has the value (older servers and MariaDB
are best effort; a missing value is left out, not shown as an error):

- R3.1 Source identity: `Source_UUID`, `Source_Server_Id`, `Source_User`, and the
  connection status from `replication_connection_status` (service state, last heartbeat,
  last queued transaction and its timestamps).
- R3.2 Delay: `SQL_Delay` and `SQL_Remaining_Delay`, marked clearly as a configured delay, so
  a delayed replica is not read as a lagging one.
- R3.3 Applier: `Replica_SQL_Running_State`, the coordinator state, and **one row per worker**
  from `replication_applier_status_by_worker`: service state, last error (number, message,
  timestamp), the transaction being applied and the last applied transaction with its
  original commit, immediate commit and apply timestamps. A worker with an error is
  highlighted. The number of workers shown is bounded (design fixes the limit).
- R3.4 Error timestamps: `Last_IO_Error_Timestamp`, `Last_SQL_Error_Timestamp`.
- R3.5 Filters: the `Replicate_*` columns, and the channel filters from
  `performance_schema.replication_applier_filters` when present. Only filters that are set
  are shown.
- R3.6 Connection settings: SSL on or off, connect retry and retry count, heartbeat
  interval, the retained positions as today.
- R3.7 What is shown now (threads, lag, positions, unapplied bytes, relay log, auto position,
  errors) stays.

### R4. Findings that name things

A block "Facts to look at" at the top of the page, after the summary. Each line names the
channel (and the worker where it applies). Plain facts, not advice. Examples (the design fixes
the exact rules and thresholds):

- A channel with a stopped IO or SQL thread.
- A channel with an error, with errno, message and the failing worker.
- A channel with lag at or above the existing warning limit (`LAG_WARN_SECONDS`).
- A channel with a configured delay (information, not a fault).
- A channel with a large unapplied backlog or a large relay log.
- A channel whose lag is `NULL`.
- A binlog client (R6) that is not encrypted and not on the local host, and a remote client
  without compression, named by user and host. Information level, no advice.
- With the title in the warning colour when something is listed, in the success colour when
  nothing is.

### R5. GTID sets readable

- R5.1 Every GTID set is split at the commas into entries, one per line. All lines start at
  the same column, so the server UUIDs line up. This holds for Executed, Purged and Retrieved.
- R5.2 Retrieved is shown **per channel** (inside the channel block), not as the union. The
  server-level GTID block keeps Executed and Purged.
- R5.3 In a set, the UUID and the ranges are coloured differently (UUID one colour, ranges
  another, the `:` dim). A very long list of ranges for one UUID wraps under the same column.
- R5.4 The copy text keeps the same lines, plain.

### R6. Replication clients (replaces "Connected Replicas")

- R6.1 The list is every connection with `PROCESSLIST_COMMAND LIKE 'Binlog%'` (`Binlog Dump`
  is position based, `Binlog Dump GTID` is GTID based). One row per connection: host (the
  port is not shown), user, kind of streaming (`position` or `GTID`, from the command, with the
  command text in the copy), state, and how long the connection has been open (`TIME`),
  **human readable** (`45s`, `12m 05s`, `3h 20m`, `5d 4h`), never a raw number of seconds.
  The copy text has the same readable form with the plain seconds next to it.
- R6.2 Per row, the connection facts: **encrypted** (yes with the TLS version, for example
  `TLSv1.3`, or no) and **compressed** (yes with the algorithm, `zlib` or `zstd`, or no; from
  `Compression` and `Compression_algorithm`), and the **bytes sent** on the connection
  (`Bytes_sent`), with the rate between two loads when the view has loaded twice (live
  updates), so a stuck or very busy stream is visible.
  - Encryption is read from `Ssl_version` of the connection: a value such as `TLSv1.3`
    means encrypted, an **empty** value means not encrypted (user's finding on a real server).
    `CONNECTION_TYPE` is not used for this decision. The cipher (`Ssl_cipher`) is shown
    next to the version when the extras are kept (open question 1).
  - Bytes are shown in units (`1.4 GB`, `812 KB`, as `_format_bytes`), the rate as
    `12 MB/s`. The copy text also has the plain byte count (`schema-details` R4.3).
  - Sizes and times use one helper for the whole tab, so the summary table, the blocks
    and the clients list read the same way.
- R6.3 The host is shown as the server reports it (name or address). A host that is empty or
  `localhost` is shown as it is. A connection over a socket is shown as `socket`.
- R6.4 A row that matches a replica in `SHOW REPLICAS` is marked **MySQL replica** and shows its
  server id and replica UUID. A client that does not register (a CDC tool, `mysqlbinlog`)
  has no mark. The match is made only when it is unambiguous (the design fixes the rule; a
  row that cannot be matched is shown without a mark, never with a wrong one). `SHOW
  REPLICAS` is read only when the process list has at least one row. Rule: first by host
  (one row and one client with the same non-empty host); then, if exactly one client and
  exactly one row are left over, they are paired (every registered replica has its own dump
  thread, so one client and one row left over are the same server; this covers a replica
  with no `report_host`, whose `Host` is empty). With two or more left over nothing is
  paired. A client with no mark shows a dim `-` in the column (and `-` in the copy).
- R6.5 The rows are sorted: unencrypted or uncompressed remote clients are not hidden or
  moved; the order is host, then user. A summary line gives the totals (clients, GTID and
  position based, encrypted, compressed).
- R6.6 When no client is connected the block says "No replication clients connected." and is left
  out when the server writes no binary log.
- R6.7 One read statement for the clients when there are none, two when there are (design
  section 3: first the dump threads of `performance_schema.threads`, then
  `status_by_thread` for those thread ids only, so the status table is never scanned for
  all connections; amended by the design, 2026-12-16). The
  fallbacks for an older server without `status_by_thread`/`performance_schema` leave out
  only the encryption, compression and bytes columns. The statement needs no privilege that
  the Process List does not already need (the design checks what a user without
  `PROCESS` sees: a thread of another user is not visible).
- R6.8 The verdict and the `PRIMARY — N replicas connected` banner use the number of
  clients (`N replication clients`) instead of the `SHOW REPLICAS` count.
- R6.9 Server detection is not changed (it already reads the threads).

Suggestions beyond the ones asked for, for the user to keep or drop (open question 1):

- **TLS version and cipher** next to "encrypted" (an old `TLSv1.2` cipher is worth seeing).
- **Bytes sent and its rate** (R6.2).
- **Kind of streaming** `GTID` or `position` (asked for).
- **MySQL replica mark with server id and UUID** (R6.4).
- **Findings** (R4): a client without encryption that is not on the local host; a
  remote client without compression; a client user that also has other privileges is not
  checked (no extra reads).
- **Open time** (`TIME`, human readable, asked for): a very short time on a long-lived client
  shows reconnect loops.
- **Per-user count**: the number of clients per user in the summary line.

### R7. Graph

- R7.1 One chart, one line per channel, the same time window and refresh interval as today
  (30 minutes). The y axis uses the largest value of any line, with the existing floor so a
  flat 0 reads as a baseline.
- R7.2 A legend under the chart names every channel with its colour. Colours are theme
  variables and different from each other; the same channel keeps the same colour while the
  view is open.
- R7.3 Where lines share a cell (a braille cell has one colour): lines with equal values
  coincide and are interleaved along x, so every channel stays visible in its own colour
  and y stays exact (no vertical offset); for different values the highest takes the cell.
  A channel with no lag value at a moment (`NULL`) leaves a gap, not a 0.
- R7.4 The graph is shown when at least one channel has a value; with a single channel it
  looks like today.
- R7.5 History is kept per channel name for the window. A channel that disappears is dropped
  from the legend after the window.
- R7.6 **The graph is drawn at full size at once** (user's finding: today it first shows small
  and grows when live updates start). Cause, found in the code: `_render_view` reads the width
  at draw time as `max(self.size.width - 4, 20)`, and a widget in a tab that is not shown
  yet, or not laid out yet, reports width 0, so the chart is drawn at the minimum width.
  The fix is the one of `monitoring-graph-render` (archived in `0.9.0`): the view stores the
  draw arguments, skips drawing while the width or height is 0, and redraws in `on_resize`.
  This holds for the first load, for a return to the tab, for a terminal resize, and for the
  legend. The InnoDB Status chart (`_render_hll_chart`) uses the same draw pattern; the
  design checks it and fixes it the same way if it shows the same fault.
- R7.7 A test draws the view inside a hidden tab, shows the tab, and asserts that the chart
  is drawn at the full width and not at the minimum (pattern of the existing
  `test_monitoring_graph_render.py`).

### R8. Look

- R8.1 Every block has a coloured title and a thin rule above it, as on the schema page
  (`schema-details` amendment 1). Colours are theme variables; no hard-coded colours in the
  new code. Thread states, errors and findings use the same colour words as the other views.
- R8.2 Labels are right-aligned and dimmed as in `_kv_block`; a long host, channel name or error
  does not break the layout.
- R8.3 The focus frame and the footer keys stay as they are (`keybindings`, `focus-frame` rules).

### R9. Loading and rules that must still hold

- R9.1 The UI thread never sends a statement. Loads run on a worker over the Monitoring
  connection (UI connection fallback), as now.
- R9.2 The new SQL lives in `src/mydba_tui/sql/` as `.sql` files with the usual header; the
  design states the number of statements per load and keeps it small (SQL Round Trips rule).
  A missing table or column (older server, MariaDB, no privilege) falls back softly and is
  remembered per connection.
- R9.3 A failed optional read hides only its own part. A lost connection and an access error
  on the main status read are shown as today.
- R9.4 Live updates (`L`), interval (`I`), refresh (`R`) and copy (`G`, `F`) work as today;
  the copy text includes the summary, the findings, every block and the GTID lines (plain,
  with units and plain byte counts as in `schema-details` R4.3).
- R9.5 The cost of a load is stated in the design (statements, rows, time) and checked on a
  real server with two or more channels, local and over a slow link.

### R10. Help and docs

- R10.1 `administration/replication` is rewritten for the new tab (What it is, Using this
  view, DBA notes): summary table, findings, graph legend, delay versus lag, workers, GTID
  reading. `monitoring/panel`, `guides/read-replication-lag` and the keys reference are updated.
- R10.2 `docs/administration.md` (Replication), `docs/monitoring.md`, `docs/architecture.md`
  if it lists the sub-tab, `README.md`, `ROADMAP.md`, `CHANGELOG.md` and the test count are
  aligned when the spec is done.

### R11. Tests

- R11.1 Readers: several channels in one result, one channel, none, a channel with `NULL`
  lag, a failing worker, a server without the performance_schema tables, `SHOW SLAVE STATUS`
  column names, MariaDB.
- R11.2 Findings and the verdict with several channels.
- R11.3 GTID splitting: one set, several UUIDs, multi-line input, empty, very long ranges.
- R11.4 The chart with one, two and many channels, a gap, the legend.
- R11.4a Replication clients: none, one MySQL replica (matched), a client that cannot be
  matched, a position based and a GTID based client, encrypted (`TLSv1.3`) and plain (empty
  `Ssl_version`), compressed with `zlib` and `zstd`, an empty host, a socket connection, a
  server without `status_by_thread`; the readable time and bytes (seconds, minutes, hours,
  days; bytes to terabytes; zero; `NULL`).
- R11.5 A UI test of the tab with two channels (summary, blocks, findings, copy text), and a
  test that the Monitoring tabs no longer include Replication.
- R11.6 The removed Monitoring parts have no leftovers: sampler tests are updated, the
  help coverage tests pass.

## Not in this spec

- Any action that changes replication (start, stop, reset, skip, change source).
- Group Replication member views and Galera changes, except that the existing Galera block
  keeps working and takes the new look.
- Alerts, history stored after the view is closed, or comparing replicas with each other.
- Background sampling of replication while the tab is not open (see open question 2).

## Open questions for the user

1. **Replication clients (R6).** Time, bytes and the TLS version are decided (draft 3). Still
   open: the TLS cipher, the MySQL replica mark with server id and UUID, the two
   findings, the per-user count? Suggestion: keep all except the per-user count.
   Also: should a row show the user's host as given by the server only, or also try to
   resolve it (no; the server already does that, and the app sends no extra lookup)?
None. All questions are answered (see the decisions from the review).

## Decisions from the review (2026-12-16)

1. **Replication clients extras: all kept** except the per-user count, which was only a
   suggestion to leave out: TLS version and cipher, bytes sent and its rate, the MySQL replica
   mark with server id and UUID, the two findings, the readable open time.
2. **Graph history only while live updates are on (`L`)**, as in Administration today; no
   background sampling. Opening the tab loads once. The graph is drawn at full size from
   the first draw (R7.6).
3. **A channel with a configured delay** (`SQL_Delay`) is shown as "delayed by N s" and is
   left out of the lagging finding (R3.2, R4).
4. **Backlog and relay log limits:** the user has no numbers; the design proposes them and
   states them in the page and in the help, and they are fixed (no setting before the settings
   editor, 0.11.0). The lag limit stays at 30 s.
5. **Equal lines are interleaved along x** so every channel stays visible (a flat line at 0
   for each healthy channel); y stays exact and `NULL` stays a gap (user's decision, later
   session).
6. **Leftover match and the dash (user's decision, option A, later session).** A real server
   showed an empty `Host` in `SHOW REPLICAS` (`report_host` was not set), so the host rule
   never matched. After the host pairs, one client and one row left over are paired; an
   unmatched client shows a dim `-` (R6.4).

## Amendment 1 (approved by the user, later session): graph and sub-tabs

Found by the user while testing the built tab on a real server with two channels. It changes
R2 (layout), R7 (graph) and R8; where it differs, this amendment wins.

### Findings

- **Equal lines hide each other.** Two healthy channels are both at 0 s: one line. The
  interleave of R7.3 (alternate cell columns) was tried and reads as a dashed two-colour
  line, not as two lines (user's finding).
- **Gaps in the line ("a dot, empty space, two dots").** The graph puts each sample on the
  x axis by its age in a fixed 30-minute window. A 100-column chart has about 200 dot columns;
  at a 30 s interval the window holds 60 samples, so each sample lands 3 to 4 columns after the
  previous one, and the line joins dots only in neighbouring columns. The line breaks into
  isolated dots (cause read in `renderers/chart.py`; to be shown again by a test).
- **The page is long.** With several channels the user scrolls past the channel blocks to
  reach the clients or the GTID sets.

### A1. One dot per sample, the window follows

- A1.1 Every sample is one dot column of the graph. The time window is not fixed: it is the
  number of dot columns of the chart times the spacing of the samples. At a 5 s interval and
  190 dot columns that is about 16 minutes; at 30 s about 95 minutes; a wider terminal shows
  a longer window.
- A1.2 Samples come from loads: on the interval while live updates are on (`L`), and when the
  user presses `R` or opens the tab otherwise. The spacing is therefore not always regular.
  The x axis labels come from the **real timestamps** of the samples: the left label is the age
  of the oldest sample shown (`-14m`), the right label is `now`. When the spacing is clearly
  uneven the left label is marked with `~`.
- A1.3 The newest sample is at the right edge and the line grows to the left until the chart is
  full (as today). The history holds as many samples as the widest chart needs (the design
  fixes the cap, about 1000 samples); the newest samples that fit are drawn.
- A1.4 Neighbouring samples are always joined (vertical join of the line), so a line has no
  gaps unless a lag value is missing (`NULL`, a gap by decision).
- A1.5 The old fixed 30-minute window (R7.1, R7.5) and the Monitoring graphs are not part of
  this change; the Monitoring graphs keep their own renderer.

### A2. Equal lines: only the first is visible (fallback A2.5; replaces R7.3 interleave)
- A2.1 to A2.2 (equal lines drawn apart, one text row up per channel, with a dim note under
  the legend) were built, checked in the real app and **replaced by the fallback A2.5** by the
  user's decision. They are no longer in the code.
- A2.5 **Fallback (user's decision, in use):** in the combined graph (General tab), when several
  channels have the same value at the same place, only the first line in legend order is
  visible there. Later lines are not moved (no shift, no offset rows). For different values in
  one cell the highest value takes the cell (ties by legend order). Every line stays at its true
  y value. The channel graphs keep every channel visible. There is no note under the legend
  (it shows each channel's exact value).
- A2.3 `NULL` stays a gap, not a line at 0 (user's decision).
- A2.4 The legend values (latest lag per channel) and the summary table stay exact.

### A5. Taller graph and a lower axis floor (user's idea, later session)

- A5.1 The combined graph (General tab) is **12 rows** high (it is 6 today); the graph of a
  channel tab is **8 rows** high. The two axis rows are extra, as today.
- A5.2 The y axis never ends below **3 s** (it is 5 s today). With lag in whole seconds,
  a flat line at 0 sits on the baseline and a real lag of 1 s is clearly above it; the axis still
  grows to the highest value of any line.
- A5.3 The graph needs the height in the General tab. On a terminal that is too low for it the
  General tab scrolls (it is a scrolling pane); no layout breaks.

### A3. A graph of its own in each channel tab

- A3.1 Every channel tab (A4) has its own graph under its title: one line, its own y scale
  (floor 5 s), the same x axis rules (A1), in the colour of the channel. A channel with lag 0
  shows a clear flat line at the baseline (8 rows high, axis floor 3 s, A5).
- A3.2 The graph of a channel tab is drawn at full size at once and redrawn on resize, as the
  combined graph (R7.6, R7.7).

### A4. Sub-tabs: General and one per channel

- A4.1 The Replication tab has sub-tabs. The first, **General**, holds the graph with its
  legend, the findings, the channel summary table, Replication Clients, Binary Logs, the server
  GTID block and Galera/PXC. The banner (verdict) and the live status line stay above the
  sub-tabs, so the verdict is always visible.
- A4.2 After General there is one sub-tab per channel, named `channel: <name>`, and
  `channel: default` for the unnamed channel. A long name is cut in the label and shown whole
  inside. It holds the channel's graph (A3) and the blocks of today's channel block: Source,
  Position, Applier and workers, Delay, Last transaction, Errors, Filters, GTID retrieved.
- A4.3 Tabs follow the channels: when a load shows a channel that is new, its tab is added;
  when a channel is gone, its tab is removed. The active sub-tab and the scroll position of each
  tab are kept across loads and live updates, and the content is updated in place.
- A4.4 The label of a channel tab is drawn in the colour of that channel (the colour of its
  line and legend entry; R8 and the colour decision of the user stay).
- A4.5 Each sub-tab scrolls on its own with the arrow, page, Home and End keys (the fix of the
  scrolling review). `R`, `L`, `I`, `G` and `F` work from any sub-tab.
- A4.6 `G` and `F` copy and save the **whole** report of all sub-tabs, as today (decision 2
  below), headed by the verdict.
- A4.7 Help: one new topic `administration/replication-channel` for all channel tabs
  (What it is, Using this view, DBA notes); General keeps `administration/replication`. Every tab
  declares its topic, so the help coverage tests pass.
- A4.8 With many channels the tab bar scrolls; nothing else limits the number.

### Tests (added to R11)

- A1: the chart has one dot column per sample (no gaps at 5 s, 30 s and 60 s intervals, with
  fewer and with more samples than columns); the labels come from timestamps; uneven spacing
  is marked.
- A2: two and three equal lines show only the first one's colour at its true row; lines equal
  only in part of the window; different values (the highest takes a shared cell); a `NULL` gap;
  a single line unchanged; no note under the legend.
- A3 and A4: General plus two channel tabs; a channel appears and goes away between loads; the
  active tab and the scroll position are kept; tab names (`channel: a`, `channel: default`);
  the label colour equals the legend colour; keys work from a channel tab; copy has every tab;
  the chart of a hidden channel tab is drawn at full width after it is shown.

### Decisions (user, later session)

1. **Overlap:** option (b), a graph of its own per channel tab, plus the combined graph with
   equal lines drawn apart (the user's idea: the first line at its value, the next ones above it).
   The gap is one text row, not two dots, because of the one colour of a braille cell (see A2.1).
2. `G` and `F` keep copying the whole report.
3. One help topic for all channel tabs.
4. Many channels: the tab bar scrolls; long names are cut in the label.
5. One dot per sample and a window that follows the width and the spacing of the samples.
6. **Fallback in use (A2.5):** of equal lines only the first is visible in the combined graph; the
   spread of decision 1 was built, checked and replaced.
7. **Braille look:** the "2 dots + space" pattern of the lines is font rendering (a braille glyph
   draws its two dot columns close and leaves a gap to the next cell; the Monitoring graphs and
   other tools look the same). Accepted by the user: no change to how lines are drawn.

## Amendment 2 (approved by the user, later session): fixed time window, one graph height

Found by the user in the real app after Amendment 1: the time span of the x axis keeps changing
while samples arrive (the window was "the samples that fit", so it grows until the chart is
full), and the General graph is higher than the channel graphs.

### A6. A fixed time window from the width and the interval

- A6.1 The window of every replication graph is **fixed**: `window = dot columns × refresh
  interval` (example: 100 dot columns at 5 s give 500 s, about 8 minutes). It is computed when
  the chart is drawn first and again only when the chart width or the refresh interval
  changes (terminal resize, `I`). Samples do not change it.
- A6.2 The x axis labels are fixed for that window: the left label is the window
  (`-8m 20s`), the right label `now`. The `~` mark of A1.2 is removed.
- A6.3 Each sample is placed by its **time**: one dot column is one interval, the newest
  sample at the right edge, older ones to the left by their age. With live updates on, one
  tick gives one dot, so the line is continuous. Two neighbouring samples are joined when they
  are at most 1.5 intervals apart (so a tick that comes a little late or early does not break
  the line); a longer pause between samples (live off, a manual `R`, a lost connection) leaves a
  gap, which is the truth. Two samples in one dot column: the newest is drawn.
- A6.4 History: samples older than the widest window the chart can need are dropped; the
  cap of 1000 samples stays as a safety limit.
- A6.5 Replaces A1.1 to A1.3 where they differ. A1.4 (neighbours joined) now follows A6.3.
  `NULL` stays a gap; the first of equal lines is visible (A2.5); braille stays.

### A7. One graph height

- A7.1 The General graph and the channel graphs have the same height: **10 rows** (A5.1
  changes from 12 and 8; the two axis rows are extra, so a graph takes 12 lines). The y axis is
  A8.

### A8. A y axis with round numbers, about one second per dot

- A8.1 A 10-row graph (A7) has 40 dot rows. The y axis ends at **40 s** by default (replaces
  the 3 s floor of A5.2). One dot is 40/39 of a second (39 steps from the bottom dot to the top
  dot), so every whole second has its own dot except one pair in the whole range, which shares
  a dot (lag is reported in whole seconds). The lag warning limit (30 s) is three quarters up.
- A8.2 When the highest lag in the window is above 40 s, the axis grows in steps of 40 s:
  top = `40 × ceil(max / 40)` (80 s, 120 s, 160 s, ...). It shrinks again when the high
  values leave the window.
- A8.3 The labels show the top (`40s`, `80s`, `120s`) and `0`. The same rule for General and
  every channel graph (one height, A7).
- A8.4 User's choice: round numbers over an exact one dot per second (an exact second per dot
  would need a top of 39 s for 10 rows, or 31 s for 8 rows).

, recomputed on resize and on an interval change
   (user's idea; Dolphie keeps a rolling window of time-stamped samples, 10 minutes by default
   in its `MetricManager`).
9. One graph height for General and the channels: 10 rows.
10. Y axis with round numbers: 40 s by default, growing in steps of 40 s (80, 120, ...); about
    one second per dot (user's choice over the exact 31 s of an 8-row graph).
11. The lines stay braille. A terminal app can not ship its own font (the terminal draws every
    character with its own font, also over ssh and SSM), and the hybrid of solid glyphs for flat
    parts was shown to the user in their terminal and not taken.
