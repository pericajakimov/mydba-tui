# Project Status

> Living document. This is the first thing to read when starting a new session.
> Keep it short and current. Update it whenever a spec starts, finishes, or a
> decision is made.

Last reviewed: 2026-11-29

---

# Where We Stand

`mydba` is a keyboard-first Textual TUI for professional MySQL DBAs.
Milestones 1 to 7 are implemented. Milestone 8 (Polish) and the path to 1.0
remain.

| Area | State |
|---|---|
| Foundation, config, logging, themes | Done |
| Connection Manager (profiles, `.my.cnf`, `.mylogin.cnf`, SSL, SSH, reconnect) | Done |
| Object Browser (all object types, DDL, dependencies, grants, sample data) | Done |
| SQL Workspace (editor, highlighting, EXPLAIN, autocomplete, formatter, session log) | Done |
| Export Framework (10 formats, interactive and streaming) | Done |
| Administration (Process List, Connections, Transactions, InnoDB Locks, Metadata Locks, InnoDB Status, Users, Variables, Status, Replication, Performance) | Done |
| Monitoring (Overview, InnoDB, Throughput, Locks, Replication) | Done |
| Polish | In progress: error handling (`error-handling-polish`) and the connection model (`connection-model`) done; next per the backlog |

## Health Snapshot (2026-11-21, test count updated 2026-11-29)

- 79 source files, about 17.7k lines of Python; 44 test files (as of 2026-11-21).
- `ruff check`: pass. `mypy src`: pass. `pytest`: 438 passed on 2026-11-21;
  567 passed after `innodb-status` and `error-handling-polish`; 689 passed after
  `connection-model` (2026-12-06).
- Working tree clean; last commit `8dd7578` (monitoring dashboard).
- Version in `pyproject.toml` is still `0.1.0`; the only git tag is `v0.1.0`.
  All work since then sits under `[Unreleased]` in `CHANGELOG.md`.

## Known Housekeeping

- **Venv path (fixed 2026-11-21):** the project was moved from
  `~/Development/github/mydba-tui`; the `.venv` console scripts
  (`.venv/bin/pytest`, `mypy`, `ruff`) still have the old path in their
  shebang. The editable install was refreshed, and tools work with
  `.venv/bin/python -m pytest` and `-m mypy`. The `make` targets already use
  `python -m`, so they work. Cleanest fix when convenient: delete `.venv` and
  run `make install-dev`.
- **CHANGELOG (reworked 2026-11-29):** the planned `0.1.0` to `1.0.0` sections
  were removed (planned work lives in `ROADMAP.md`); `[0.1.0]` now records the
  real 2026-07-17 skeleton tag; `[Unreleased]` describes the current feature
  set by module. When a release is cut, rename `[Unreleased]` to the version
  and add the compare link.
- **Docs vs reality:** `docs/17-roadmap.md` still lists "Version 0.x" steps that map to
  finished milestones. Align when the next release is cut.

---

# Backlog (Candidate Specs)

Ordered by suggested priority. Pick one at a time. Each becomes its own spec in
`.kiro/specs/<name>/`.

| # | Candidate | Why | Source doc | Size |
|---|---|---|---|---|
| 1 | ~~`connection-model`~~ (done 2026-12-06) | Three connections to the same server: SQL Workspace (`mydba [sql workspace]`, the user's session), UI (`mydba [tui]`: browser, Administration details and kills, autocomplete), and Monitoring (`mydba [monitoring]`: background sampling and all Administration data loading). Removes "Connection busy" waits, keeps tool queries out of the user's transaction and session settings, and fills Monitoring graphs in the background. ADR-0008 (Proposed) changes ADR-0002 (see Open Question 5) | `docs/adr/ADR-0002-one-process-one-connection.md` | M-L |
| 2 | `performance-and-rendering` | Large result sets, big schemas, startup time, redraw cost; measure first | `ROADMAP.md` M8 | M |
| 3 | `themes-and-config-polish` | Additional themes, configurable colours (`docs/13-configuration.md`) | `docs/13-configuration.md` | S-M |
| 4 | `query-history` | Persist SQL history across sessions; search it | `ROADMAP.md` Future Ideas | M |
| 5 | `search-and-command-palette` | Find objects quickly; central command access | `ROADMAP.md` Future Ideas | M |
| 6 | `grid-alignment` | All numbers in all grids (Administration, Performance, results) right-aligned; today most are left-aligned. Do it as one pass over the table renderers and the `DataTable` columns | `docs/09-rendering.md`, `docs/03-ui-principles.md` | S |
| 7 | `terminal-compatible-keybindings` | The app must work in any terminal, without a list of supported terminals. Some `Ctrl+Shift+` combinations (reconnect, format, export, save log) are not delivered by every terminal, so they should be replaced by keys that are. Deferred on purpose; `connection-model` adds none (cancel is `F9`). Must also rework the whole SQL Workspace key set, which has grown messy (many `Ctrl+`, `Ctrl+Shift+`, and function keys with no clear scheme); do it as one coherent keymap, not key by key | `docs/04-navigation.md`, `docs/08-sql-workspace.md` | S-M |
| 8 | `release-1-0-readiness` | Stable config and plugin API, single-file executables for Linux and macOS, offline install, cross-platform checks, README screenshots and demo GIFs, docs pass | `docs/14-packaging.md`, `docs/15-plugin-architecture.md` | L |

Suggested order rationale: `connection-model` first (an architecture fix that
the rest builds on), then Polish items that make daily use better, then larger
items. The former `monitoring-background-sampling` item is now part of
`connection-model` (decided 2026-11-29).

Not planned (see `ROADMAP.md` Out of Scope): a full IDE, replacing PMM or
Grafana, deployment or migration tooling, automation platform.

---

# Active Spec

None. Pick the next one from the backlog.

# Completed Specs

| Spec | Finished | Notes |
|---|---|---|
| `connection-model` | 2026-12-06 | Three connections to one server (SQL Workspace, UI, Monitoring), background Monitoring sampling, Administration loading off the UI thread, auto-reconnect, `F9` cancel, session icons; `.kiro/specs/connection-model/`. ADR-0008, MDBA-0027. 689 tests. |
| `error-handling-polish` | 2026-11-29 | Shared error classifier and format, lost-connection handling, unavailable vs. empty, working app log, connection guard after a segfault on concurrent use; `.kiro/specs/error-handling-polish/`. MDBA-0026. |
| `innodb-status` | 2026-11-29 | Administration InnoDB Status tab; `.kiro/specs/innodb-status/`. Also set the supported-server policy (MDBA-0024). |
| (earlier work) | | Work before 2026-11 was delivered without specs; see `CHANGELOG.md` |

---

# Open Questions

Record questions here instead of in chat. Answer them by editing this file.

1. **Release plan.** Do we cut `0.2.0` (or similar) now to capture everything in
   `[Unreleased]`, or keep going to `1.0`? This decides the next version heading
   in `CHANGELOG.md` and the `pyproject.toml` version (still `0.1.0`).
2. **Test coverage targets.** UI tests exist; is there a minimum coverage goal
   before 1.0?
3. ~~**Background Monitoring sampling.**~~ Answered 2026-11-29: yes, a
   dedicated Monitoring connection (`mydba [monitoring]`) that samples in the
   background, as part of the `connection-model` spec and ADR-0008.
4. ~~**Target server matrix for 1.0.**~~ Answered 2026-11-29 (MDBA-0024): MySQL
   8.0, 8.4, 9.7 and later (incl. 26.x) with Percona and Aurora variants are
   first-class; MySQL 5.7 and MariaDB are best-effort. Still open: the exact
   Percona and Aurora versions in the CI/test matrix.
5. **Connection model.** Direction agreed 2026-11-29: keep "one server per
   process" from ADR-0002, but use three connections to it, recorded in a new
   ADR-0008: SQL Workspace (`mydba [sql workspace]`, the user's session, manual
   reconnect only), UI (`mydba [tui]`, browser, Administration, autocomplete), and
   Monitoring (`mydba [monitoring]`, background sampling and Administration data loading). UI and Monitoring reconnect automatically and fall back to single-connection mode if they
   cannot. The SQL Workspace shows its session ID; the Process List and the
   lock and transaction tabs mark the tool's sessions. All questions answered
   2026-12-06; see the spec and the Active Spec section.

---

# Decisions Made in This Document

| Date | Decision |
|---|---|
| 2026-11-21 | Adopt Spec-Driven Development for features; small fixes stay in normal chat. See `docs/21-spec-driven-development.md`. |
| 2026-11-21 | Specs live in `.kiro/specs/<kebab-name>/`; project memory lives in the docs, not in chat. |
| 2026-11-29 | Supported servers: MySQL 8.0, 8.4, 9.7+ (incl. 26.x), Percona and Aurora variants first-class; MySQL 5.7 and MariaDB best-effort. See MDBA-0024. |
| 2026-11-29 | The single shared connection is to be replaced by two connections to the same server (Workspace and tool), as its own spec `connection-model` after `error-handling-polish`. Until then the connection guard (error-handling-polish task 12a) keeps the single connection safe. See Open Question 5. |
| 2026-11-29 | `connection-model` requirements: three connections (`mydba [sql workspace]`, `mydba [tui]`, `mydba [monitoring]`); the SQL Workspace shows its session ID; the tool's sessions are marked in the Process List and the lock and transaction tabs; UI and Monitoring reconnect automatically; background Monitoring sampling is part of the spec. Goal: run a long statement and use the rest of the tool at the same time. |
| 2026-12-06 | `connection-model` design review: cancel is `F9` only (`Ctrl+C` stays copy; `Ctrl+Shift+C` is not delivered by many terminals); Monitoring samples in the background after the first open and stays on; the Monitoring connection also runs all Administration data loading (first load, `R`, live refresh) on worker threads (details and kills stay on the UI connection); manual reconnect always drops and reopens all three connections (`X` outside the Workspace asks first while the SQL session is alive: proposed, R5); tool limits are documented only. ADR-0008 and MDBA-0027 added as Proposed. |
| 2026-11-29 | License is MIT (MDBA-0025). Distribution will be a self-contained single-file executable for Linux and macOS, built when 1.0 is ready to ship. README screenshots (PNG) and demo GIFs are added after the product is stable. |
