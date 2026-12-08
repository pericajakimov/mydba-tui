# Monitoring

## Purpose

The Monitoring module provides a lightweight, real-time overview of the operational state of the connected MySQL server.

Its purpose is **situational awareness**, not deep performance analysis.

`mydba` is not intended to replace monitoring systems such as PMM, Grafana, CloudWatch, or similar tools. Instead, it should allow a DBA connected over SSH to quickly answer the question:

> "Is this server currently under load, and what is happening right now?"

---

# Design Goals

The Monitoring module should:

- Load quickly.
- Consume minimal server resources.
- Require no additional configuration.
- Present only the most useful operational metrics.
- Be readable in a terminal.
- Avoid overwhelming the user.

---

# Philosophy

Monitoring is intentionally kept simple.

When detailed performance analysis is required, dedicated monitoring platforms should be used.

The Monitoring page exists to provide a quick operational snapshot while working interactively on the server.

---

# Refresh Model

Monitoring updates automatically (live) at a configurable refresh interval.
Because it is a dashboard, live updates are ON by default (unlike the
Administration tabs, which load once and are opt-in live).

Sampling runs on its own connection (`mydba [monitoring]`) and its own thread.
It starts the first time you open Monitoring and then **keeps running in the
background**, whichever screen is shown, so the graphs are already filled when
you come back.

The interval is the shared `refresh_interval` setting, cycled in-app through the
fixed choices 5, 10, 30, and 60 seconds with the `I` key (the same setting and
choices used by the Administration live tabs). The default is 5 seconds. Live
updates can be paused/resumed with `L`, and a manual sample is available with
`R`.

Every tick is two statements (two network round trips; `docs/16-coding-standards.md`,
SQL Round Trips): `SHOW GLOBAL STATUS` for the counters, and one select
(`sql/monitoring/tick.sql`) that returns the few variables, the InnoDB history
list length, and the blocked-session summary of the Locks sub-tab. The counters
stay on `SHOW GLOBAL STATUS` because `performance_schema.global_status` has no
`Com_*` counters. When the server or account cannot run the select (no
`performance_schema` or `sys`, no privilege), the tick uses separate statements
instead and remembers that for the connection; the variables are then re-read
every 60 ticks. Replication is read in the same tick only on a server with
replica channels (from detection at connect), and only the replica status that
the Replication sub-tab shows; a standalone server, a primary, or an Aurora
writer or reader sends no replication statement while sampling. On Aurora over
an SSH tunnel a tick went from 10 statements and 3.3 s to 2 and about 0.67 s.

Per-second rates (queries/sec, bytes/sec, ...)
are computed as the delta of a counter between two consecutive snapshots divided
by the elapsed time; a counter going backwards (a server restart) is treated as
zero rather than a spike.

One snapshot per tick feeds **all** sub-tabs (not just the visible one), so
every graph's history stays continuous and switching sub-tabs never leaves a
stale gap. Collected history is session-local and rolling; nothing is persisted.

The Monitoring connection is also the background connection for all data loading of the Administration tabs (first load, `R`, live refresh) (see `docs/07-administration.md`). It carries the
same fixed limits as the UI connection (lock waits 5 s, `max_execution_time`
10 s).

---

# Screen Layout

The Monitoring screen is reached from the Object Browser with the `M` key. It is
organized into sub-tabs (like the Administration Performance tab), each a
compact 2×2 grid of live graphs plus an instant-metrics strip.

## Graph boxes and the time axis

Each graph sits in its own bordered box titled with the metric name, and shows
a current/peak readout, a y-axis (max at top, 0 at bottom, with units), and a
fixed-window x-axis. The x-axis always spans a fixed window (30 minutes): the
newest sample sits at the right edge ("now") and the line fills from the right
toward the left as history accumulates — the window does not grow. The same
fixed-window braille chart renderer is shared with the Replication tab's
replica-lag graph so they look and behave identically.

A graph draws only when its box has a real size and draws again from the stored
series whenever the box is resized (first layout, its sub tab shown, the terminal
resized), so it never appears small or waits for the next sampler tick. A graph in
a hidden sub tab keeps its data and draws when the tab is shown. At `DEBUG`,
`app.log` has one `Graph draw: id=… size=WxH points=N ms=…` line per draw and
`Graph skipped: id=… size=0x0` when a draw is held back for lack of a size.

## Sub-tabs

- **Overview** — the one-glance dashboard: queries/sec, threads connected,
  InnoDB rows read/sec, InnoDB rows written/sec; instant metrics for connections
  used/max, threads running, and uptime.
- **InnoDB** — buffer pool hit rate (%), pages flushed/sec, rows read/sec, row
  lock waits/sec; instant metrics for buffer pool size, dirty-page percentage,
  history list length (purge lag), and log waits.
- **Throughput** — statement mix (SELECT/sec vs writes/sec = insert+update+
  delete, both from the global `Com_*` command counters — i.e. statements
  issued, not rows or engine operations), network bytes received/sec and
  sent/sec; instant metrics for total bytes in/out, slow queries, aborted
  connects, and connection errors.
- **Locks** — the live pulse of contention: row lock waits/sec, average row lock
  wait time, table locks waited/sec, current row-lock waits; instant metrics for
  the current blocked-session count and longest current wait (from the same sys
  source as the Administration InnoDB Locks tab). Go to Administration to see
  *who* is blocked.
- **Replication** — a focused live replica-lag graph plus per-channel IO/SQL
  thread state and seconds behind, reusing the Administration replication
  service and lag chart. On a non-replica it shows a short note instead of a
  graph.

## Instant metrics

Each sub-tab has a metrics strip below its graphs for values better shown as
numbers than as graphs (see the per-sub-tab lists above), followed by a status
line showing whether live updates are on and the current interval.

---

# Server Awareness

The Monitoring module adapts to the connected server.

Examples include:

- Oracle MySQL
- AWS Aurora
- Percona Server
- Percona XtraDB Cluster

Only metrics that can be reliably collected on the detected platform should be displayed.

---

# Performance Impact

Monitoring queries must be lightweight.

The module should avoid:

- Expensive table scans
- Large metadata queries
- Frequent complex joins

The Monitoring page must never become a noticeable source of database load.

All metrics are best-effort: the Locks sub-tab's blocked-session count needs the
sys schema (absent on MariaDB, a best-effort target), the InnoDB history list length needs the
`trx_rseg_history_len` metric enabled, and some counters depend on
performance_schema instruments. Where a single value can't be read it degrades
to a dash or an empty graph. If the status counters themselves can't be read
(for example a missing privilege), the metrics strip shows the server's error
and errno with a hint instead.

---

# Pause and Resume

Live sampling can be paused and resumed at any time with the `L` key, and a
manual sample is available with `R`. Leaving the screen does not stop sampling;
a pause set with `L` stays until you resume it. A detail modal on top does not
affect it.

A statement running in the SQL Workspace does not affect Monitoring: it has its
own connection.

If the Monitoring connection is lost, it reconnects by itself (the status bar
shows "reconnecting (n/10)") and sampling resumes; the graphs have a gap for the
time it was down. If it cannot be restored (or was never opened), Monitoring
samples on the UI connection only while its screen is shown, says so on the
screen, and the graphs have gaps for the time spent elsewhere. In
single-connection mode a running SQL Workspace statement makes the dashboard skip
samples and `R` shows "Connection busy". Press `X` to rebuild the missing
connections.

---

# Historical Data

The Monitoring module displays only data collected during the current application session.

It is **not** a historical monitoring system.

Long-term metrics remain the responsibility of dedicated monitoring platforms.

---

# SQL Transparency

All SQL executed by the Monitoring module is written to the SQL log.

This allows DBAs to understand exactly how each metric is calculated and optimize or replace queries in future versions if needed.

---

# Future Enhancements

Possible future additions include:

- Buffer Pool activity
- Redo log throughput
- Temporary table creation rate
- Network traffic
- Replica topology overview
- Group Replication status
- Galera / PXC cluster status
- Aurora-specific replica information
- Custom user-defined monitoring widgets

These features are intentionally deferred to keep the initial implementation focused and lightweight.

---

# Design Principles

The Monitoring module follows these principles:

- Lightweight by default.
- Operational awareness over deep analytics.
- Minimal impact on the database.
- Automatic refresh only while active.
- Clear visual presentation.
- SQL transparency.
- Extensible architecture.
