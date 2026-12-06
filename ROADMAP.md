# mydba Roadmap

This document provides a high-level overview of the planned evolution of **mydba**.

Detailed implementation plans are documented in `docs/17-roadmap.md`. This file serves as a quick reference for contributors and users.

---

# Vision

The long-term goal of `mydba` is:

> Build the best terminal-based MySQL administration tool for professional MySQL DBAs.

The project focuses on making experienced DBAs more productive through a fast, keyboard-first, metadata-first terminal interface.

---

# Current Status

**Project Phase:** Active development

The core interactive workflow is implemented. A DBA can connect to a server,
browse metadata, and write and run SQL end to end.

Implemented:

- Foundation — TUI application, logging, configuration, theme support
- Connection Manager — profiles, environment grouping, backend detection,
  `.my.cnf` / `.mylogin.cnf`, SSL, SSH tunnel, explicit Reconnect
- Object Browser — schemas, tables, views, routines, events, triggers, DDL,
  dependencies, grants, sample data
- SQL Workspace — editor, MySQL syntax highlighting, execution, EXPLAIN,
  vertical output, JSON rendering, session logging, autocomplete, formatter
- Export Framework — pluggable, auto-discovered exporters (CSV, CSV-semicolon,
  TSV, SQL INSERT/batch, JSONL, JSON, XML, HTML, Markdown), interactive and
  streaming direct export

Implemented (continued):

- Administration — tabbed screen with Process List (live, filterable, kill
  sessions, open query in workspace), Connections (grouped counts), Transactions
  (active InnoDB transactions with statement history), InnoDB Locks and Metadata
  Locks (blocking waits with kill-blocker), InnoDB Status (history list
  length trend, transaction summary, latest deadlock), Users (SQL-driven grouping with
  grants on demand), Variables, Status, Replication (a role/vendor-aware
  cockpit with a live lag graph), and Performance (sys-schema diagnostics: top
  queries, users/hosts, waits, I/O, tables/indexes, full scans, memory, each
  with row drill-down). The live-capable tabs load once and offer opt-in live
  updates with a configurable, shared refresh interval.

Implemented (continued):

- Monitoring — a live dashboard of curated braille graphs organized into
  sub-tabs (Overview, InnoDB, Throughput, Locks, Replication), each a 2×2 grid
  plus an instant-metrics strip. Metrics come from SHOW GLOBAL STATUS deltas;
  graphs use a fixed 30-minute window that fills from the right; live by default
  with a shared, cyclable refresh interval.

Implemented (continued):
- Connection model — three connections to one server (SQL Workspace, UI,
  Monitoring) with background Monitoring sampling, Administration data loading off
  the UI thread, automatic reconnect for the tool's connections, `F9` cancel, and
  icons for the tool's own sessions (ADR-0008).
In progress / next:
- Polish (performance, rendering, additional themes). Error handling and the
  connection model are done.

---

# Milestones

## Milestone 1 — Foundation ✅ Done

- Repository bootstrap
- Project documentation
- Build system
- Logging framework
- Configuration framework
- Basic TUI application
- Theme support

---

## Milestone 2 — Connection Manager ✅ Done

- Connection profiles
- Environment grouping
- Backend detection
- `.my.cnf` integration
- `.mylogin.cnf` integration
- SSL support
- SSH tunnel support
- Reconnect

---

## Milestone 3 — Object Browser ✅ Done

- Schemas
- Tables
- Views
- Procedures
- Functions
- Events
- Triggers
- DDL viewer
- Dependencies
- Grants
- Sample data

---

## Milestone 4 — SQL Workspace ✅ Done

- SQL editor
- Syntax highlighting
- Query execution
- Result history
- Vertical output
- JSON rendering
- EXPLAIN support
- SQL logging
- SQL autocomplete
- SQL formatter

---

## Milestone 5 — Administration ✅ Done

- Process List ✅
- Connections ✅
- Transactions ✅
- InnoDB Locks ✅
- Metadata Locks ✅
- InnoDB Status ✅
- Users ✅
- Variables ✅
- Status ✅
- Replication ✅
- Performance (sys schema diagnostics) ✅


---

## Milestone 6 — Monitoring ✅ Done

- Overview (QPS, connections, InnoDB rows) ✅
- InnoDB (buffer pool, flushing, row activity, lock waits) ✅
- Throughput & Traffic (statement mix, network bytes) ✅
- Locks & Contention (lock-wait rates, blocked sessions) ✅
- Replication lag graph ✅
- Fixed-window braille graphs, live by default, shared refresh interval ✅

> Future: background collection while working elsewhere in the app (likely on a
> dedicated sampling connection) so returning to Monitoring shows already-filled
> graphs.

---

## Milestone 7 — Export Framework ✅ Done

- CSV (comma and semicolon)
- TSV
- SQL INSERT (single and batch)
- JSONL
- JSON
- XML
- HTML
- Markdown
- Streaming (direct) exports
- Plugin-based, auto-discovered exporter interface

---

## Milestone 8 — Polish 🔜 Planned

- UI improvements
- Performance tuning
- Better rendering
- Error handling refinements ✅ (consistent errors with errno and hints,
  lost-connection handling, unavailable vs. empty, working application log,
  crash fix for concurrent connection use)
- Connection model ✅ (one server, three connections: SQL Workspace, UI,
  Monitoring; background Monitoring sampling; automatic reconnect for the tool's
  connections; `F9` cancel; own-session marking; ADR-0008)
- Additional themes
- Configuration enhancements

---

## Version 1.0

The first stable release will include:

- Stable architecture
- Stable configuration
- Stable plugin interface
- Cross-platform support
- Offline installation
- Complete documentation
- Production-ready workflows

---

# Future Ideas

Potential future enhancements include:

- Search
- Command palette
- Query history across sessions
- Additional exporters (Excel, Parquet, compressed output)
- Advanced dependency analysis
- Vendor-specific plugins
- Performance improvements

These features are intentionally deferred until the core workflow is complete.

---

# Out of Scope

The project does **not** aim to become:

- A full database IDE
- A monitoring platform
- A deployment tool
- A migration framework
- An automation platform

Its focus remains interactive MySQL database administration.

---

# Guiding Principle

Every new feature should answer one question:

> **Does this make a professional MySQL DBA faster and more effective during day-to-day work?**

If the answer is **yes**, it belongs in `mydba`.

If not, it should be reconsidered or postponed.
