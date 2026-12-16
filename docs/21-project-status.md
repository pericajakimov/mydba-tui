# Project Status

> Living document. This is the first thing to read when starting a new session.
> Keep it short and current. Update it whenever a spec starts, finishes, or a
> decision is made.

Last reviewed: 2026-12-16

---

# Where We Stand

`mydba` is a keyboard-first Textual TUI for professional MySQL DBAs.
**Version 0.9.0** (cut 2026-12-14). Milestones 1 to 7 are implemented and
Milestone 8 (Polish) is partly done. The plan to 1.0 is in `ROADMAP.md`
(versions 0.9.0, 0.10.0, 0.11.0, 0.12.0, then 1.0.0).

| Area | State |
|---|---|
| Foundation, config, logging, themes | Done |
| Connection Manager (profiles, `.my.cnf`, `.mylogin.cnf`, SSL, SSH, reconnect) | Done |
| Object Browser (all object types, DDL, dependencies, grants, sample data) | Done |
| SQL Workspace (editor, highlighting, EXPLAIN, autocomplete, formatter, session log) | Done |
| Export Framework (10 formats, interactive and streaming) | Done |
| Administration (Process List, Connections, Transactions, InnoDB Locks, Metadata Locks, InnoDB Status, Users, Variables, Status, Replication, Performance) | Done |
| Monitoring (Overview, InnoDB, Throughput, Locks, Replication) | Done |
| Help (`F1` browser, 72 topics, search, DBA guides) | Done |
| Polish | Error handling and the connection model done; the rest is in the backlog below |

## Health Snapshot

- `pytest`: 1491 passed after `schema-details` (2026-12-16); `make test` runs in parallel (about 1 minute, `make test-serial` about 6).
- Version `0.9.0` in `pyproject.toml` and `src/mydba_tui/__init__.py`. The git
  tag `v0.9.0` is created by the user when committing the release (and `v0.8.0` was
  created late, on the 0.8.0 release commit).
- Release 0.9.0 contents are in `CHANGELOG.md`; new work goes under
  `[Unreleased]`.

## Known Housekeeping

- **Venv path:** fixed 2026-12-14. `.venv` was deleted and rebuilt with
  `python3.12 -m venv .venv` and `make install-dev`; the console scripts now point
  at this project.
- **Single roadmap (2026-12-06):** `docs/17-roadmap.md` was merged into
  `ROADMAP.md`, which is now the only roadmap. Docs 18 to 22 were renumbered to
  17 to 21 to close the gap (decision log is `17`, project status is `21`).
- **Release process** (done for 0.9.0 on 2026-12-14): when a release is cut, rename `[Unreleased]` in
  `CHANGELOG.md` to the version, add the compare links, bump the version in
  `pyproject.toml` and `src/mydba_tui/__init__.py`, update `ROADMAP.md`.

---

# Backlog (Candidate Specs)

Grouped by target version, as in `ROADMAP.md`. Pick one at a time, in the listed
order. Each becomes its own spec in `.kiro/specs/<name>/`. Items marked
"(user note)" come from the user's own review on 2026-12-06.

## Progress at a Glance

Updated 2026-12-16. Done: 13 of 28 items.

| Version | Done | Open |
|---|---|---|
| 0.9.0 Daily Use | `app-logging` (1), `workspace-exit-speed` (2), `ui-thread-free` (2a), `remote-connection-speed` (2b), `profile-groups` (7), `grid-alignment` (8), `monitoring-graph-render` (8a), `sql-comments-and-hints` (6), `keymap-review` (3, with the old 4), `copy-text` (5), `contextual-help` (4a) | none: **released 2026-12-14** |
| 0.10.0 Insight | `schema-details` (9) | `replication-channels` (10), `performance-query-highlight` (11), `small-improvements` (11a), `object-tabs-look` (11b), `app-look-and-focus` (11c) |
| 0.11.0 Configuration and Performance | none | `settings-editor` (12), `themes-and-config-polish` (13), `performance-and-rendering` (14) |
| 0.12.0 Workflow | `credits-and-libraries` (16a) | `query-history` (15), `search-and-command-palette` (16) |
| 1.0.0 | none | `full-code-review` (17), `release-1-0-readiness` (18) |

## 0.9.0: Daily Use

| # | Candidate | What and why | Source doc | Size |
|---|---|---|---|---|
| 1 | `app-logging` **Done 2026-12-06** | Proper `app.log`: log in more detail what the app is working on (connections, screen changes, data loads, timings, errors). First, because it helps diagnose item 2 | `docs/12-security.md`, `docs/16-coding-standards.md` | M |
| 2 | `workspace-exit-speed` **Done 2026-12-06** | Going back to the Object Browser freezes the UI (the dependency graph and schema list are loaded on the UI thread on every resume: 0.4 s locally, 3.3 s over an SSH tunnel to Aurora); Administration opens 15 loads at once. Evidence from `app-logging` runs. Requirements drafted 2026-12-06 | `docs/06-object-browser.md`, `.kiro/specs/workspace-exit-speed/` | S-M |
| 2a | `ui-thread-free` **Done 2026-12-07** | The UI thread never sends a query; workers prepare the data, screens show loading or not-available states, a detector in `app.log` finds violations. Requirements drafted 2026-12-06 | `docs/02-architecture.md`, `.kiro/specs/ui-thread-free/` | M-L |
| 2b | `remote-connection-speed` **Done 2026-12-07** | Fewer round trips on slow links: combined Monitoring reads (one or two statements per tick instead of about 10), replication sampled only on replicas with version-based commands (no failing probes), one-statement session setup, no extra `SELECT DATABASE()` per run, `statements=N` in the log. Requirements drafted 2026-12-06 | `docs/10-monitoring.md`, `.kiro/specs/remote-connection-speed/` | M |
| 3 | `keymap-review` (user note, merges old `terminal-compatible-keybindings`) **Done 2026-12-08** | One review and one coherent plan for all key bindings in the SQL Workspace and the whole app. Keys must work in any terminal, without a list of supported terminals; some `Ctrl+Shift+` combinations (reconnect, format, export, save log) are not delivered by every terminal. The Workspace key set has grown messy (many `Ctrl+`, `Ctrl+Shift+`, and function keys with no clear scheme). Do it as one keymap, not key by key. Decide this before item 4 adds keys | `docs/04-navigation.md`, `docs/08-sql-workspace.md` | M |
| 4 | `sql-editor-editing` (user note) **Merged into `keymap-review`, done 2026-12-08** | Standard editing in the SQL editor: undo, redo, cut, copy, paste, select all, and the like. Also a full-screen editor (no results) and a full-screen results view (no editor) | `docs/08-sql-workspace.md` | M |
| 4a | `contextual-help` (user note, 2026-12-08; widened 2026-12-14) **Done 2026-12-14** | The full help module, with `F1` as the contextual entry: a help browser with a home page listing all topics, next/previous and history, and full-text search from the start. Topics are Markdown files in `src/mydba_tui/help/<area>/` (two sections each: "Using this view" and "DBA notes"), keys filled from the keymap. Content for every view, general topics and DBA guides. `keymap-review` binds `F1` and ships the modal empty; this spec replaces it | `docs/04-navigation.md`, `.kiro/specs/contextual-help/` | L |
| 5 | `copy-text` (user note, was `sql-copy`; widened 2026-12-09) **Done 2026-12-09** | Everything the user sees can be copied with `G`, keyboard only, to the clipboard of the user's own machine (OSC 52, also over ssh and AWS SSM). Each view prepares a copy text next to its display text: SQL-focused views give SQL with the details as `--` comments, information views give plain text, tables follow `result_format`. Whole-grid export is a separate item | `docs/09-rendering.md`, `.kiro/specs/copy-text/` | M |
| 6 | `sql-comments-and-hints` (user note) **Done 2026-12-08** | Version comments (`/*!80000 ... */`) and optimizer hints (`/*+ ... */`) are executable code, not comments; the highlighter and the DDL view must show them differently (example: the partitions part of a DDL) | `docs/09-rendering.md`, `docs/08-sql-workspace.md` | S-M |
| 7 | `profile-groups` (user note, replaces `profile-order`, closed 2026-12-07) **Done 2026-12-07** | User-defined profile groups (name, colour, order, stored in `profiles.yaml`, managed with G in the Connection Profiles screen) replace the fixed environments PROD, STAGE, QA, DEV. Needed because on a production tooling server every endpoint is PROD; the DBA wants to group by cluster, role or application. Profile field `environment` becomes `group`; the default group list is DEV, QA, STAGE, PROD (the order the user first asked for). Requirements drafted 2026-12-07 | `docs/05-connection-manager.md`, `.kiro/specs/profile-groups/` | M |
| 8 | `grid-alignment` **Done 2026-12-07** | All numbers in all grids (Administration, Performance, results) right-aligned; today most are left-aligned. One pass over the table renderers and the `DataTable` columns | `docs/09-rendering.md`, `docs/03-ui-principles.md` | S |
| 8a | `monitoring-graph-render` (user note, 2026-12-07) **Done 2026-12-07** | Each Monitoring sub tab is slow to show its real graphs: after selecting a tab the user waits a few seconds. On opening, the graphs are small and sit in the top left corner; after a few seconds they go to full scale. Find the cause (first layout and size of the plot widgets, or data loading before the first draw), measure with `app.log`, and make the graphs appear at full size at once | `docs/10-monitoring.md`, `docs/09-rendering.md` | S-M |

## 0.10.0: Insight

| # | Candidate | What and why | Source doc | Size |
|---|---|---|---|---|
| 9 | `schema-details` (user note) **Done 2026-12-16** | Enter on a database in the Object Browser shows only its own tree today. Show schema details: total size (data and index), collation and character set, object counts, and other facts a DBA wants | `docs/06-object-browser.md` | M |
| 10 | `replication-channels` (user note) | Replication tab: support multiple channels and show more detail about the replication status | `docs/07-administration.md` | M |
| 11 | `performance-query-highlight` (user note) | Performance tab, Queries: SQL highlighting in the grid, if the grid allows it | `docs/07-administration.md`, `docs/09-rendering.md` | S-M |
| 11a | `small-improvements` (user note, 2026-12-16) | A set of small changes from the user's notes (to be given when the spec starts). First item: auto increment usage (percent of the column type's range used) in the table General tab; `schema-details` already shows it per schema | `docs/06-object-browser.md` | S |
| 11b | `object-tabs-look` (user note, 2026-12-16) | The look and the information of the schema page on the object info tabs: coloured blocks, findings that name tables, columns and indexes (duplicate indexes from the `sys` views), grants. Notes: `.kiro/specs/object-tabs-look/requirements.md` | `docs/06-object-browser.md` | M |
| 11c | `app-look-and-focus` (user note, 2026-12-16) | Theme-aware colours everywhere, and a visible frame on what has focus on every screen (SQL Workspace pattern; done for the Object Browser tree and the schema page). Notes: `.kiro/specs/app-look-and-focus/requirements.md` | `docs/03-ui-principles.md` | M |

## 0.11.0: Configuration and Performance

| # | Candidate | What and why | Source doc | Size |
|---|---|---|---|---|
| 12 | `settings-editor` (user note) | A settings window: a UI to view and edit `settings.yaml` | `docs/13-configuration.md` | M |
| 13 | `themes-and-config-polish` | Additional themes, configurable colours | `docs/13-configuration.md` | S-M |
| 14 | `performance-and-rendering` | Large result sets, big schemas, startup time, redraw cost; measure first | `ROADMAP.md` | M |

## 0.12.0: Workflow

| # | Candidate | What and why | Source doc | Size |
|---|---|---|---|---|
| 15 | `query-history` | Persist SQL history across sessions; search it | `ROADMAP.md` | M |
| 16 | `search-and-command-palette` | Find objects quickly; central command access | `ROADMAP.md` | M |
| 16a | `credits-and-libraries` (user note, 2026-12-07) **Done 2026-12-07** (written as a docs change, no spec; `docs/22-credits-and-libraries.md`) | Docs only. Credit that the look of the app is inspired (only inspired, no code used) by Dolphie and Harlequin, with links, in `README.md` and the docs. Add one document that lists every library the project uses (runtime and dev), what each is used for, and its licence; check first whether this is already documented (today only sqlglot, Textual and mysql-connector are mentioned in passing) | `README.md`, `docs/00-vision.md`, `docs/02-architecture.md`, `pyproject.toml` | S |
| 16b | `grid-export` (user note, 2026-12-09) | Export a whole Administration grid (Process List, Performance and the others) through the same Export process as the SQL Workspace results (formats, streaming). Split from `copy-text`, which copies one row. Later than 0.9.0 | `docs/11-export-framework.md`, `.kiro/specs/copy-text/` | M |

## 1.0.0

| # | Candidate | What and why | Source doc | Size |
|---|---|---|---|---|
| 17 | `full-code-review` (user note, 2026-12-07) | Full review of the whole code base, run with the strongest reasoning model available: unused code and files, unneeded or redundant tests, simplification, better structure, comments and docstrings. Last feature-level work, after all other specs, so it covers everything; tests must stay green and behaviour must not change | `docs/16-coding-standards.md` | L |
| 18 | `release-1-0-readiness` | Stable config and plugin API, single-file executables for Linux and macOS, offline install, cross-platform checks, README screenshots and demo GIFs, docs pass **Reminder: the user runs the final test round under all terminals of `docs/24-terminal-test-plan.md` (every function, not only the clipboard) and records the result.** | `docs/14-packaging.md`, `docs/15-plugin-architecture.md` | L |

Order rationale: logging first so the slowness can be measured; the keymap before
any feature that adds keys; editing and copy next because they are used all day;
Object Browser and Administration detail after that; settings and performance
once there is more to configure and measure; history and search last.

Not planned (see `ROADMAP.md` Out of Scope): a full IDE, replacing PMM or
Grafana, deployment or migration tooling, automation platform.

---

# Active Spec

None. `schema-details` (9) finished 2026-12-16. Next in 0.10.0 Insight: `replication-channels` (10),
`performance-query-highlight` (11), `small-improvements` (11a), `object-tabs-look` (11b) and
`app-look-and-focus` (11c).

---

# Completed Specs

| Spec | Finished | Notes |
|---|---|---|
| `schema-details` | 2026-12-16 | The schema page of the Object Browser. The details of all schemas are read once after connect (5 aggregate statements on the Monitoring connection, `R` reads again), kept in memory, and drawn on selection without any statement. Blocks: schema (character set, collation, encryption, read only), size (with free of file), objects, storage engines, 10 largest tables, facts to look at that name the tables (no primary key, other collation, fragmented, auto increment at 80% or more), and grants (global and schema level with pattern grants, then table, view, column, procedure and function grants; `ALL PRIVILEGES`, wrapped lists, accounts in three colours). Look: coloured titles with a rule, findings coloured warning or success, one colour per grant level, theme variables only, a focus frame on the tree and the page. Found while building: `columns.column_key = 'PRI'` misses tables with only a unique `NOT NULL` key (the check reads `table_constraints`); `data_free` can exceed the data, so the page shows the free share of the file. Also: `make test` in parallel with `pytest-xdist` (about 1 minute). Confirmed by the user in the real app. `.kiro/specs/schema-details/`. MDBA-0036. 1491 tests. |
| `contextual-help` | 2026-12-14 | The full help module. `F1` opens a help browser (a big modal) at the topic for the focused part of the screen: the panel with no sub tab focused, the sub tab, or the open detail window. Home page, next and previous (`N`, `P`), history (`[`, `]`), search (`Ctrl+F`, `/`) over title, keywords, headings and text with ranked results and highlighted words, `G` and `F` for the page. 71 topics as Markdown files in `src/mydba_tui/help/` (three parts each: What it is, Using this view, DBA notes; longer introductions for the module panels), keys filled from the key map, fixed callout words, themed colours. Four DBA guides. A screen declares its topic with `@help_topic`; tests fail for a declared topic with no file, an invalid or unused file, a tab with no topic, a wrong callout word, or a key name not in the key map. Rules in `docs/25-help-content-guide.md` and `.kiro/steering/help-content.md`. Changes while building: a modal instead of a full screen, the third section `What it is`; one drill-down topic for Performance; no Settings topic (placeholder screen). Confirmed by the user in the real app. `.kiro/specs/contextual-help/`. MDBA-0035. 1412 tests. |
| `copy-text` | 2026-12-09 | `G` copies what is shown and `F` saves it to a file on every screen and detail view (in the SQL editor `Ctrl+G` copies, `Ctrl+S` saves; on the results `G` and `F`). Each view builds its copy text next to its display text: views about SQL give statements closed with `;` and the other lines as `-- ` comments (pasteable and runnable), information views give plain text, tables follow `result_format`. The copy reaches the user's own clipboard also from a server over ssh or AWS SSM (OSC 52, `tmux` options, local tools, the `clipboard` setting with `auto`, `osc52`, `local`, `off`), and the message says what was done (green, "sent to the terminal", or a warning). Also fixed on the way: the Performance breakdown tables are `DataTable`s like the main grids, one focus frame everywhere, the Workspace focuses the editor and `F4` works from the real focus, the statement in the results is highlighted. Confirmed by the user in the real app. Terminal checks are the final test round (`docs/24-terminal-test-plan.md`). Whole-grid export is the later item `grid-export`. `.kiro/specs/copy-text/`. MDBA-0034. 1308 tests. |
| `keymap-review` | 2026-12-08 | One keymap for the whole app (backlog items 3 and 4 merged; `sql-editor-editing` closed into it). `ui/keymap.py` is the one table that builds every screen's bindings (letters in both cases); `docs/23-key-reference.md` lists every key, ours and Textual's, and tests keep table, document and installed Textual in line. Module keys `B A M W C` work from every module (`ui/navigation.py`; `S` kept for Settings). SQL Workspace: `F1` help (empty modal), `F2` more-actions menu, `F3` format, `F4` focus, `F5` run, `F6` explain menu, `F7` editor full screen, `F8` results full screen, `F9` cancel, `F10` exit; `Ctrl+A` select all; format, file load and "send SQL" are one undo step each. `K` kills a connection or blocker, `Q` a query, `H` hide sleeping, `T` to Workspace, Groups move with `Shift+Up` / `Shift+Down`. Two-line footer (`ui/widgets/key_footer.py`) with `Ctrl+P` shown. Checked: a focused input consumes letter keys before priority bindings (typing in filters is safe). Confirmed by the user in the real app. `.kiro/specs/keymap-review/`. MDBA-0033. 1131 tests. |
| `sql-editor-editing` | 2026-12-08 (closed, merged) | Merged into `keymap-review` before any code: the editing keys, `Tab`, and the full-screen editor and results views share the key pool with the whole keymap. `.kiro/specs/sql-editor-editing/` stays as history. |
| `sql-comments-and-hints` | 2026-12-08 | One tokenizer and style table (`utils/sql_tokens.py`) for the Rich views and the SQL Workspace editor (`SqlTextArea`); version comments (`/*!80000 ... */`, MariaDB `/*M!` too) and hints (`/*+ ... */`) shown as code with their own styles; the formatter (`workspace/formatting.py`) keeps and formats them and lays out partition clauses, and leaves only statements sqlglot cannot read as written; the SQL log keeps all comments and writes `///` where a `--` or `#` comment ends. Confirmed by the user in the real app. Observation: sqlglot rewrites `` DEFINER=`u`@`h` `` to `DEFINER="u"@"h"` (valid unless `ANSI_QUOTES`); not changed. Highlighting 105 KB takes about 54 ms per edit (typical statements a few ms). `.kiro/specs/sql-comments-and-hints/`. MDBA-0032. 1004 tests. |
| `monitoring-graph-render` | 2026-12-07 | Monitoring graphs draw only when their box has a size and redraw on resize (`on_resize` in `MetricGraph` and `ReplicationMonView`), from the history in memory; no more small graphs in the top left corner for a few seconds. `Graph draw` and `Graph skipped` DEBUG lines. Confirmed by the user in the real app; no before and after timings were recorded. `.kiro/specs/monitoring-graph-render/`. 956 tests. |
| `grid-alignment` | 2026-12-07 | Numeric columns right-aligned (header included) in all Administration grids, Variables and Status, breakdown detail grids and SQL Workspace results; one rule in `renderers/table.py` (numbers or blanks only, formatted values with a fixed unit list incl. `ps` and `bytes`); Performance grids colour number-shaped values. `.kiro/specs/grid-alignment/`. 953 tests. |
| `profile-groups` | 2026-12-07 | User-defined profile groups (name, colour, order) replace the fixed environments, stored in `profiles.yaml` (`profile_groups`); profile field `group`; Connection Profiles screen: cursor skips headers, `Ungrouped` last, `G` opens a Groups screen (add, edit, delete, move with `U` / `N`, rename renames profiles). `.kiro/specs/profile-groups/`. MDBA-0031. 909 tests. |
| `profile-order` | 2026-12-07 (closed, superseded) | Closed before any code: the fixed environment order is replaced by user-defined groups, spec `profile-groups`. `.kiro/specs/profile-order/` stays as history. |
| `remote-connection-speed` | 2026-12-07 | Fewer round trips on slow links. On Aurora over SSH: Monitoring tick 10 statements and 3.3 s to 2 and 0.67 s (`SHOW GLOBAL STATUS` plus one select; replication only with replica channels), detection 7 to 1, session setup 3 to 1 per connection, InnoDB Status 4 to 2, no `SELECT DATABASE()` per Workspace run, version-based replication statements, `statements=N` in `app.log`, `scripts/probe_round_trips.py`. Fallbacks remembered per connection. `.kiro/specs/remote-connection-speed/`. MDBA-0030 and the SQL Round Trips rule. 883 tests. |
| `ui-thread-free` | 2026-12-07 | The UI thread never sends a statement: node expansion, object tabs and DDL, sample data, Administration details and kills, autocomplete, and the Monitoring fallback read on workers (`BackgroundLoad`, `use="ui"`); a `Query on UI thread` detector in `app.log`; sampler stop and connection close on a retire thread. `.kiro/specs/ui-thread-free/`. ADR MDBA-0029. 779 tests. |
| `workspace-exit-speed` | 2026-12-06 | Returning to the Object Browser no longer freezes the UI (3.3 s to 31-81 ms on Aurora over SSH): schema list merged and dependency graph built in the background (`ui/background.py`), server detection moved to the connect worker, Administration loads only the shown tab. `.kiro/specs/workspace-exit-speed/`. 750 tests. |
| `app-logging` | 2026-12-06 | `app.log` with run id, thread, redaction, start and stop lines, `--log-level`, load and action timing, screen navigation timing, UI-thread stall watchdog; `.kiro/specs/app-logging/`. MDBA-0028. Checked on a local server and on Aurora over an SSH tunnel; the findings started `workspace-exit-speed` and `remote-connection-speed`. 725 tests. |
| `connection-model` | 2026-12-06 | Three connections to one server (SQL Workspace, UI, Monitoring), background Monitoring sampling, Administration loading off the UI thread, auto-reconnect, `F9` cancel, session icons; `.kiro/specs/connection-model/`. ADR-0008, MDBA-0027. 689 tests. |
| `error-handling-polish` | 2026-11-29 | Shared error classifier and format, lost-connection handling, unavailable vs. empty, working app log, connection guard after a segfault on concurrent use; `.kiro/specs/error-handling-polish/`. MDBA-0026. |
| `innodb-status` | 2026-11-29 | Administration InnoDB Status tab; `.kiro/specs/innodb-status/`. Also set the supported-server policy (MDBA-0024). |
| (earlier work) | | Work before 2026-11 was delivered without specs; see `CHANGELOG.md` |

---

# Open Questions

Record questions here instead of in chat. Answer them by editing this file.

1. ~~**Release plan.**~~ Answered 2026-12-06: cut `0.8.0` now, then reach 1.0 in
   small versions (0.9.0 to 0.12.0). See `ROADMAP.md`.
2. **Test coverage targets.** UI tests exist; is there a minimum coverage goal
   before 1.0?
3. ~~**Background Monitoring sampling.**~~ Answered 2026-11-29: yes, a
   dedicated Monitoring connection (`mydba [monitoring]`) that samples in the
   background, as part of the `connection-model` spec and ADR-0008.
4. ~~**Target server matrix for 1.0.**~~ Answered 2026-11-29 (MDBA-0024): MySQL
   8.0, 8.4, 9.7 and later (incl. 26.x) with Percona and Aurora variants are
   first-class; MySQL 5.7 and MariaDB are best-effort. Still open: the exact
   Percona and Aurora versions in the CI/test matrix.
5. ~~**Connection model.**~~ Answered 2026-12-06 and implemented (ADR-0008).
6. **Snippets, saved queries, favorites.** Moved to "After 1.0" in `ROADMAP.md`
   (proposed 2026-12-06). Confirm or pull them into a version.
7. ~~**ADR-0008 and MDBA-0027 status.**~~ Answered 2026-12-14: both are already
   marked Accepted (2026-12-06) in `docs/adr/ADR-0008-three-connections.md` and
   `docs/17-decision-log.md`; only this list was stale.

8. **Terminal test round before 1.0.** The user tries the app under the terminals in
   `docs/24-terminal-test-plan.md` (macOS Terminal, iTerm2, Windows Terminal, GNOME
   Terminal and others; local, ssh, AWS SSM, with and without `tmux`) and records
   what works. Not a spec; a release task of `release-1-0-readiness`.
---

# Decisions Made in This Document

| Date | Decision |
|---|---|
| 2026-11-21 | Adopt Spec-Driven Development for features; small fixes stay in normal chat. See `docs/20-spec-driven-development.md`. |
| 2026-11-21 | Specs live in `.kiro/specs/<kebab-name>/`; project memory lives in the docs, not in chat. |
| 2026-11-29 | Supported servers: MySQL 8.0, 8.4, 9.7+ (incl. 26.x), Percona and Aurora variants first-class; MySQL 5.7 and MariaDB best-effort. See MDBA-0024. |
| 2026-11-29 | `connection-model` requirements: three connections (`mydba [sql workspace]`, `mydba [tui]`, `mydba [monitoring]`); the SQL Workspace shows its session ID; the tool's sessions are marked in the Process List and the lock and transaction tabs; UI and Monitoring reconnect automatically; background Monitoring sampling is part of the spec. |
| 2026-12-06 | `connection-model` design review: cancel is `F9` only (`Ctrl+C` stays copy); Monitoring samples in the background after the first open; the Monitoring connection also runs all Administration data loading; manual reconnect always drops and reopens all three connections; tool limits are documented only. ADR-0008 and MDBA-0027 added as Proposed. |
| 2026-11-29 | License is MIT (MDBA-0025). Distribution will be a self-contained single-file executable for Linux and macOS, built when 1.0 is ready to ship. README screenshots (PNG) and demo GIFs are added after the product is stable. |
| 2026-12-07 | Keep Paramiko (LGPL-2.1) for SSH tunnels; the licence conditions for the 1.0 executables are in `docs/22-credits-and-libraries.md` and are handled in `release-1-0-readiness`. Dolphie and Harlequin are credited as visual inspiration only. Backlog added: `monitoring-graph-render`, `credits-and-libraries` (done), `full-code-review` (last before 1.0 readiness). |
| 2026-12-07 | Rule (MDBA-0030, `docs/16-coding-standards.md` SQL Round Trips): get the data a screen needs in as few round trips as possible, preferably one; combined reads with a fallback; no multi-statement mode. |
| 2026-12-07 | `profile-order` closed and replaced by `profile-groups`: user-defined profile groups (name, colour, order in `profiles.yaml`, key `profile_groups`, managed in the app) replace the fixed environments; profile field `environment` becomes `group` with no fallback or migration code (the user edits their own `profiles.yaml`); defaults DEV, QA, STAGE, PROD. Reason: on a production tooling server every endpoint is PROD. |
| 2026-12-08 | `keymap-review` and `sql-editor-editing` merged and done: one key table, keys that work in any terminal, same module letter everywhere, `F1` help in its own spec `contextual-help`. See MDBA-0033. |
| 2026-12-09 | `copy-text` done: one copy key (`G`, `Ctrl+G` in the editor), one save key (`F`, `Ctrl+S` for the SQL), OSC 52 to reach the user's own clipboard from a server, SQL views copy as runnable SQL with `-- ` comments, `Ctrl+F` kept free for a future search. See MDBA-0034. Whole-grid export split off as `grid-export` (later version). |
| 2026-12-14 | Cut `0.9.0` (Daily Use): all twelve items done, version bumped, `[Unreleased]` renamed in the changelog, tags `v0.8.0` (on the 0.8.0 release commit) and `v0.9.0`. Next version is 0.10.0 Insight. |
| 2026-12-14 | `contextual-help` done: the in-app help is Markdown files in the package (one per topic, three sections), a help browser opened with `F1` as a big modal, search from the start, keys from the key map, and tests that make help part of every screen. Rule: a change to a screen includes its help topic (`.kiro/steering/help-content.md`). See MDBA-0035. |
| 2026-12-16 | `schema-details` done: schema details are read once for all schemas after connect and cached (MDBA-0036); findings name the tables concerned, not only counts; colours are theme variables (`$text-*`), a focused area has a visible frame; `make test` runs in parallel. Follow-up specs: `object-tabs-look` (11b), `app-look-and-focus` (11c). |
| 2026-12-06 | Cut `0.8.0` now (the roadmap's old 0.9 label was not reached). One roadmap file only: `docs/17-roadmap.md` merged into `ROADMAP.md`. Path to 1.0 is 0.9.0 Daily Use, 0.10.0 Insight, 0.11.0 Configuration and Performance, 0.12.0 Workflow. `terminal-compatible-keybindings` merged into `keymap-review`. |
