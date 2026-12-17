# mydba Roadmap

The single source of truth for **what is done, what we are doing now, and what is
planned**. Read this first when starting a session.

- What was built, release by release: [`CHANGELOG.md`](CHANGELOG.md).
- Architecture decisions: [`docs/decision-log.md`](docs/decision-log.md) and `docs/adr/`.
- How specs are written, built and archived: [`docs/spec-driven-development.md`](docs/spec-driven-development.md).

> **Vision:** the best terminal-based MySQL administration tool for professional
> MySQL DBAs: fast, keyboard-first, metadata-first. Start small, deliver early,
> avoid over-engineering, prefer refinement over feature accumulation.

---

# Now

| | |
|---|---|
| **Released** | **0.9.0 Daily Use** (2026-12-14) |
| **Working on** | **0.10.0 Insight**: 3 of 7 specs done |
| **Active spec** | none |
| **Next up** | `small-improvements` |
| **Tests** | 1704 passing (`make test` about 1 minute) |
| **Last updated** | 2026-12-17 |

**Status legend:** ✅ done · 🔄 in progress · ⬜ planned · ➖ closed or merged (no work)

**Progress to 1.0:** 0.9.0 ✅ released · 0.10.0 🔄 (3/7) · 0.11.0 ⬜ (0/3) · 0.12.0 ⬜ (1/4) · 1.0.0 ⬜ (0/2)

---

# What Works Today

| Area | Status |
|---|---|
| Foundation: TUI application, logging, configuration, themes | ✅ |
| Connection Manager: profiles, groups, `.my.cnf` and `.mylogin.cnf`, SSL, SSH tunnel, reconnect | ✅ |
| Object Browser: all object types, DDL, dependencies, grants, sample data, schema page | ✅ |
| SQL Workspace: editor, highlighting, EXPLAIN, autocomplete, formatter, session log | ✅ |
| Administration: Process List, Connections, Transactions, InnoDB Locks, Metadata Locks, InnoDB Status, Users, Variables, Status, Replication (channels, clients, graph), Performance | ✅ |
| Monitoring: live graphs (Overview, InnoDB, Throughput, Locks), background sampling | ✅ |
| Export Framework: 10 formats, interactive and streaming | ✅ |
| Help: `F1` browser, 72 topics, search, four DBA guides | ✅ |
| Polish: error handling, three connections, `F9` cancel, auto-reconnect | ✅ |
| Polish: look and focus, settings editor, performance | ⬜ see 0.10.0 and 0.11.0 |

---

# Path to 1.0

Each version is a small set of specs, listed in suggested build order. Versions
and their content can change; record the change here.

## ✅ 0.9.0: Daily Use (released 2026-12-14)

**Goal:** remove the daily friction in the SQL Workspace and the app keys. Specs
are in `.kiro/specs/_archive/0.9.0/`.

| Status | Spec | What it did | Size |
|---|---|---|---|
| ✅ | `app-logging` | `app.log` with run id, timings, redaction, stall watchdog | M |
| ✅ | `workspace-exit-speed` | Returning to the Object Browser no longer freezes the UI (3.3 s to 31-81 ms on Aurora over SSH) | S-M |
| ✅ | `ui-thread-free` | The UI thread never sends a statement; a detector in `app.log` finds violations | M-L |
| ✅ | `remote-connection-speed` | Fewer round trips on slow links (Monitoring tick 10 statements to 2) | M |
| ✅ | `keymap-review` | One keymap for the whole app, keys that work in any terminal (merged `sql-editor-editing`) | M |
| ➖ | `sql-editor-editing` | Merged into `keymap-review` | M |
| ✅ | `sql-comments-and-hints` | Version comments and optimizer hints shown and formatted as code | S-M |
| ✅ | `copy-text` | `G` copies what is shown, to the user's own clipboard, also over ssh and AWS SSM | M |
| ✅ | `profile-groups` | User-defined profile groups (name, colour, order) | M |
| ➖ | `profile-order` | Closed, superseded by `profile-groups` | S |
| ✅ | `grid-alignment` | Numbers right-aligned in every grid | S |
| ✅ | `monitoring-graph-render` | Monitoring graphs appear at full size at once | S-M |
| ✅ | `contextual-help` | `F1` help browser: contextual topics, home, history, search | L |

## 🔄 0.10.0: Insight (in progress)

**Goal:** show more of what a DBA needs to know, and make every view look and
behave the same.

| Status | Spec | Scope | Size |
|---|---|---|---|
| ✅ | `schema-details` | Schema page: size, objects, engines, largest tables, findings that name tables, grants; read once after connect, `R` refreshes. Done 2026-12-16, MDBA-0036 | M |
| ✅ | `replication-channels` | Replication in one place (Administration; the Monitoring sub-tab is removed): sub-tabs General and one per channel, one graph line per channel with a fixed time window, findings that name the channel and worker, replication clients from the thread list, readable GTID sets. Done 2026-12-16, MDBA-0037 | M |
| ✅ | `performance-query-highlight` | Performance, Top Queries and Full Scans: the `query` cell highlighted with the shared SQL highlighter, one line, cut at 60 characters (about 8 ms per 200 rows). Dark themes only; light themes belong to `sql-highlight-themes`. Done 2026-12-17 | S |
| ⬜ | `small-improvements` | Small changes from the user's notes (given when the spec starts). First: auto increment usage in the table General tab | S |
| ⬜ | `object-tabs-look` | The look and information of the schema page on the object tabs: coloured blocks, findings that name things, duplicate indexes. Notes: `.kiro/specs/object-tabs-look/` | M |
| ⬜ | `app-look-and-focus` | Theme-aware colours everywhere and a visible focus frame on every screen. Notes: `.kiro/specs/app-look-and-focus/` | M |
| ⬜ | `sql-highlight-themes` | Placeholder. SQL highlighting does not read well on light themes. Make the shared SQL colour scheme work on dark and light themes, everywhere SQL is shown (editor, DDL views, detail screens, session log, Performance grids). Scope and relation to `app-look-and-focus` to be decided when the spec starts | S-M |

## ⬜ 0.11.0: Configuration and Performance

**Goal:** configurable from the UI, and fast on large servers.

| Status | Spec | Scope | Size |
|---|---|---|---|
| ⬜ | `settings-editor` | A settings window to view and edit `settings.yaml` | M |
| ⬜ | `themes-and-config-polish` | Additional themes, configurable colours | S-M |
| ⬜ | `performance-and-rendering` | Large result sets, big schemas, startup time, redraw cost; measure first | M |

## ⬜ 0.12.0: Workflow

**Goal:** find things and get back to earlier work quickly.

| Status | Spec | Scope | Size |
|---|---|---|---|
| ⬜ | `query-history` | Persist SQL history across sessions; search it | M |
| ⬜ | `search-and-command-palette` | Find objects quickly; central command access | M |
| ⬜ | `grid-export` | Export a whole Administration grid through the same Export process as the SQL Workspace results | M |
| ✅ | `credits-and-libraries` | Credits for Dolphie and Harlequin (inspiration only) and the list of libraries, `docs/credits-and-libraries.md` (docs change, no spec) | S |

## ⬜ 1.0.0: Stable Release

**Goal:** suitable for daily use by professional DBAs.

| Status | Spec | Scope | Size |
|---|---|---|---|
| ⬜ | `full-code-review` | Full review of the whole code base with the strongest reasoning model: unused code and files, redundant tests, simplification, comments. Comes after all other specs; no behaviour change, tests stay green | L |
| ⬜ | `release-1-0-readiness` | Stable config and plugin API, single-file executables for Linux and macOS, offline install, cross-platform checks, coverage target, README screenshots and demo GIFs, complete docs | L |

**Reminder for the user (before 1.0):** run the final test round under every
terminal in `docs/terminal-test-plan.md` (macOS, Windows, Linux; local, ssh,
AWS SSM; with and without `tmux`), every function and not only the clipboard,
and record the results in that document and in `docs/key-reference.md`.

---

# Open Questions

Record questions here, not in chat. Answer them by editing this list.

1. **Test coverage target before 1.0.** Is there a minimum coverage goal?
2. **Percona and Aurora versions in the test matrix.** MySQL 8.0, 8.4, 9.7+ with
   Percona and Aurora variants are first-class (MDBA-0024); the exact versions in
   the matrix are still open.
3. **Snippets, saved queries, favorites.** Proposed under *After 1.0*. Confirm, or
   pull them into a version.

---

# After 1.0 (Ideas)

Not scheduled. Each needs a reason that passes the guiding principle below.

- Snippets, saved queries, favorite objects, advanced filtering
- Additional exporters (Excel, Parquet, compressed output)
- Enhanced dependency analysis
- Plugin ecosystem: third-party exporters, custom monitoring modules, vendor-specific integrations
- Server-specific features, shown only when the server supports them: Aurora,
  Percona Server, Percona XtraDB Cluster, Group Replication
- More MySQL-compatible platforms, as long as the core stays simple
- Developer features: schema comparison, object diff viewer
- Performance: metadata caching, background loading, lazy rendering

---

# Out of Scope

`mydba` is an interactive DBA tool. It does not aim to become a full database
IDE, a replacement for PMM or Grafana, a deployment or migration tool, an
automation platform, or a multi-database abstraction layer.

---

# Guiding Principle

> **Does this make a professional MySQL DBA faster and more effective during
> day-to-day work?**

If **yes**, it belongs in `mydba`. If not, reconsider or postpone it.

---

# Keeping This File Short

- When a spec starts, set its status to 🔄 and fill *Active spec* in **Now**. When it
  finishes, set ✅, put the date and the MDBA number in the row, and update **Now**.
- When a version is **released**: move its spec folders from `.kiro/specs/` to
  `.kiro/specs/_archive/<version>/` (fix the links), and delete the roadmap section
  of the version **before** it. The roadmap keeps only the last released version,
  the version in progress, and the future. History stays in `CHANGELOG.md`, the
  decision log and the archived specs.
- Example: when 0.10.0 is released, its specs move to `_archive/0.10.0/` and the
  0.9.0 section leaves this file.
- Lasting facts learned while building (pitfalls, observations) go to the decision
  log or the spec's own `design.md`, not here.
