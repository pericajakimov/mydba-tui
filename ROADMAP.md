# mydba Roadmap

This is the single roadmap for **mydba**. It says what is built, what comes next,
and what each version needs before it is released.

- What has been built, release by release: [`CHANGELOG.md`](CHANGELOG.md).
- Current state, active spec, and the detailed backlog:
  [`docs/21-project-status.md`](docs/21-project-status.md).
- How features are specified and built: `docs/20-spec-driven-development.md`.

---

# Vision

> Build the best terminal-based MySQL administration tool for professional MySQL
> DBAs.

`mydba` makes experienced DBAs more productive through a fast, keyboard-first,
metadata-first terminal interface.

Development principles:

- Start small, deliver working software early, avoid over-engineering.
- Prioritize DBA workflows; prefer refinement over feature accumulation.
- Keep the architecture extensible and simple.

---

# Current Version: 0.8.0

Released 2026-12-06. Milestones 1 to 7 are complete and Milestone 8 (Polish) is
partly done. A DBA can connect, browse metadata, write and run SQL, administer
the server, and watch it live.

**0.9.0 (Daily Use)** added the app-wide keymap, copy and save, profile groups, the `F1` help
browser and the speed and logging work listed in the section below.

| Area | State |
|---|---|
| Foundation: TUI application, logging, configuration, themes | Done |
| Connection Manager: profiles, user-defined profile groups, backend detection, `.my.cnf` and `.mylogin.cnf`, SSL, SSH tunnel, reconnect | Done |
| Object Browser: schemas, tables, views, routines, events, triggers, DDL, dependencies, grants, sample data | Done |
| SQL Workspace: editor, highlighting, execution, EXPLAIN, vertical and JSON output, session log, autocomplete, formatter | Done |
| Administration: Process List, Connections, Transactions, InnoDB Locks, Metadata Locks, InnoDB Status, Users, Variables, Status, Replication, Performance | Done |
| Monitoring: live braille graphs in sub-tabs (Overview, InnoDB, Throughput, Locks, Replication), background sampling | Done |
| Help: `F1` browser with 71 topics, search and four DBA guides | Done |
| Export Framework: CSV, CSV-semicolon, TSV, SQL INSERT and batch, JSONL, JSON, XML, HTML, Markdown; interactive and streaming; plugin-based | Done |
| Polish: error handling and the connection model (three connections, `F9` cancel, auto-reconnect, ADR-0008) | Done |
| Polish: everything else | Planned, see below |

---

# Path to 1.0

Each version is a small set of specs. Order inside a version is the suggested
build order. Versions and their content can be adjusted; changes are recorded in
`docs/21-project-status.md`.

## 0.9.0: Daily Use

**Released 2026-12-14.**

**Goal:** remove the daily friction in the SQL Workspace and the app keys.

| Spec (planned) | Scope | Size |
|---|---|---|
| `app-logging` | Proper `app.log`: log what the app is doing, in detail (connections, screens, loads, timings, errors). Built first because it helps diagnose the next item. **Done** | M |
| `workspace-exit-speed` | Going back to the Object Browser must not freeze the UI (dependency graph and schema list off the UI thread, built once); Administration loads only the shown tab **Done** | S-M |
| `ui-thread-free` | The UI thread never sends a query: workers prepare data, screens show loading or not-available states, a detector in `app.log` finds violations. **Done** | M-L |
| `remote-connection-speed` | Fewer round trips on slow links (SSH tunnel, Aurora): combined Monitoring reads, replication sampled only on replicas with version-based commands, one-statement session setup, no extra statement per run. **Done** | M |
| `keymap-review` | One review and one coherent plan for all key bindings in the SQL Workspace and the whole app; keys that work in any terminal (no `Ctrl+Shift+` dependence) **Done** | M |
| `sql-editor-editing` | Standard editing in the SQL editor: undo, redo, cut, copy, paste, select all, and so on; full-screen editor (no results) and full-screen results (no editor) Merged into `keymap-review`. **Done** | M |
| `contextual-help` | The full help module: `F1` opens a help browser at the topic for the focused part of the screen (what it is, how to use it, DBA notes); home page, next and previous, history, and full-text search; 71 topics as Markdown files in `src/mydba_tui/help/`, keys filled from the keymap, a test that fails when a screen has no help. **Done** | L |
| `copy-text` | `G` copies everything the user sees, keyboard only, to the clipboard of the user's own machine (also over ssh and AWS SSM); SQL views copy SQL with the details as comments, information views copy plain text. **Done** | M |
| `sql-comments-and-hints` | Version comments (`/*!80000 ... */`) and optimizer hints (`/*+ ... */`) are executable code, not comments; show them differently (for example the partitions part of a DDL); the editor uses the same highlighter as the views, the formatter handles them, the SQL log keeps them. **Done** | S-M |
| `profile-groups` | User-defined connection groups (name, colour, order in `profiles.yaml`, managed in the app with G) replace the fixed environments PROD, STAGE, QA, DEV; the default list is DEV, QA, STAGE, PROD. **Done** | M |
| `grid-alignment` | Numbers right-aligned in every grid, with number colours in the Performance grids. **Done** | S |
| `monitoring-graph-render` | Monitoring sub tabs show their graphs at full size at once (today: a few seconds of wait, and small graphs in the top left corner first). **Done** | S-M |

## 0.10.0: Insight

**Goal:** show more of what a DBA needs to know.

| Spec (planned) | Scope | Size |
|---|---|---|
| `schema-details` | Enter on a database in the Object Browser shows schema details: total size, collation, object counts, grants, the largest tables, auto increment usage and other useful DBA facts, read once for all schemas after connect and refreshed with `R`. **Done** | M |
| `replication-channels` | Replication tab: multiple channels, and more detail about the replication status | M |
| `performance-query-highlight` | Performance tab, Queries: SQL highlighting in the grid, if the grid allows it | S-M |
| `object-tabs-look` | Apply the look and the information of the `schema-details` page (coloured blocks, findings that name things, duplicate indexes and more) to the table, view, routine, trigger and event tabs; notes in `.kiro/specs/object-tabs-look/` | M |
| `app-look-and-focus` | Theme-aware colours in all views, and a visible frame on whatever has focus in every module (the SQL Workspace pattern); notes in `.kiro/specs/app-look-and-focus/` | M |
| `small-improvements` | A set of small changes collected from the user's notes, the first being the auto increment usage in the table General tab (the schema view of `schema-details` already shows it for the whole schema). More notes come when the spec starts | S |

## 0.11.0: Configuration and Performance

**Goal:** make the tool configurable from the UI and fast on large servers.

| Spec (planned) | Scope | Size |
|---|---|---|
| `settings-editor` | A settings window: a UI to view and edit `settings.yaml` | M |
| `themes-and-config-polish` | Additional themes and configurable colours | S-M |
| `performance-and-rendering` | Large result sets, big schemas, startup time, redraw cost; measure first | M |

## 0.12.0: Workflow

**Goal:** find things and get back to earlier work quickly.

| Spec (planned) | Scope | Size |
|---|---|---|
| `query-history` | Persist SQL history across sessions; search it | M |
| `search-and-command-palette` | Find objects quickly; central command access | M |
| `credits-and-libraries` | Docs: credit Dolphie and Harlequin as visual inspiration (no code used), with links; one document listing all libraries used. **Done** | S |
| `grid-export` | Export a whole Administration grid through the same Export process as the SQL Workspace results (split from `copy-text`) | M |

## 1.0.0: Stable Release

**Goal:** suitable for daily use by professional DBAs.

`full-code-review` (L) comes first, after all other specs: unused code and
files, unneeded tests, simplification, comments; no behaviour change.

`release-1-0-readiness` (L) then covers:

- Stable architecture, configuration, and plugin API
- Single-file executables for Linux and macOS (built when 1.0 is ready to ship)
- Offline installation and cross-platform checks
- Comprehensive testing, with a coverage target (open question)
- README screenshots and demo GIFs
- Complete documentation
- A final test round under every terminal in `docs/24-terminal-test-plan.md` (macOS, Windows and Linux terminals, local and over ssh and AWS SSM, with and without `tmux`): every function, not only the clipboard; results recorded in that document and in `docs/23-key-reference.md` (**reminder for the user**)

---

# After 1.0 (Ideas)

Not scheduled. Each needs a reason that passes the guiding principle below.

- Snippets, saved queries, favorite objects, advanced filtering
- Additional exporters (Excel, Parquet, compressed output)
- Enhanced dependency analysis
- Plugin ecosystem: third-party exporters, custom monitoring modules, utility
  extensions, vendor-specific integrations
- Server-specific features, shown only when the server supports them: Aurora,
  Percona Server, Percona XtraDB Cluster, Group Replication
- More MySQL-compatible platforms, as long as the core stays simple
- Developer features: schema comparison, object diff viewer
- Performance: metadata caching, background loading, lazy rendering

---

# Out of Scope

`mydba` is an interactive DBA tool. It does not aim to become:

- A full database IDE
- A replacement for PMM or Grafana, or a monitoring platform
- A deployment tool or migration framework
- An automation platform
- A multi-database abstraction layer

---

# Guiding Principle

Every new feature should answer one question:

> **Does this make a professional MySQL DBA faster and more effective during
> day-to-day work?**

If the answer is **yes**, it belongs in `mydba`. If not, reconsider or postpone
it.
