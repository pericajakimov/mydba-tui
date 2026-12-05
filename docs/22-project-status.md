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
| Polish | In progress: error handling done (`error-handling-polish`); next `connection-model` |

## Health Snapshot (2026-11-21, test count updated 2026-11-29)

- 79 source files, about 17.7k lines of Python; 44 test files (as of 2026-11-21).
- `ruff check`: pass. `mypy src`: pass. `pytest`: 438 passed on 2026-11-21;
  567 passed after `innodb-status` and `error-handling-polish`.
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
| 1 | `connection-model` (active spec) | Three connections to the same server: SQL Workspace (`mydba-sqlworkspace`, the user's session), UI (`mydba-tui`: browser, Administration, autocomplete), and Monitoring (`mydba-monitoring`, background sampling). Removes "Connection busy" waits, keeps tool queries out of the user's transaction and session settings, and fills Monitoring graphs in the background. Needs ADR-0008 changing ADR-0002 (see Open Question 5) | `docs/adr/ADR-0002-one-process-one-connection.md` | M-L |
| 2 | `performance-and-rendering` | Large result sets, big schemas, startup time, redraw cost; measure first | `ROADMAP.md` M8 | M |
| 3 | `themes-and-config-polish` | Additional themes, configurable colours (`docs/13-configuration.md`) | `docs/13-configuration.md` | S-M |
| 4 | `query-history` | Persist SQL history across sessions; search it | `ROADMAP.md` Future Ideas | M |
| 5 | `search-and-command-palette` | Find objects quickly; central command access | `ROADMAP.md` Future Ideas | M |
| 6 | `release-1-0-readiness` | Stable config and plugin API, single-file executables for Linux and macOS, offline install, cross-platform checks, README screenshots and demo GIFs, docs pass | `docs/14-packaging.md`, `docs/15-plugin-architecture.md` | L |

Suggested order rationale: `connection-model` first (an architecture fix that
the rest builds on), then Polish items that make daily use better, then larger
items. The former `monitoring-background-sampling` item is now part of
`connection-model` (decided 2026-11-29).

Not planned (see `ROADMAP.md` Out of Scope): a full IDE, replacing PMM or
Grafana, deployment or migration tooling, automation platform.

---

# Active Spec

`connection-model` in `.kiro/specs/connection-model/`. Stage: `requirements.md`
revised 2026-11-29 after the first review (three connections; answers 1 to 10
applied with review notes). Awaiting answers to follow-up questions 11 to 15,
then approval. It has a "Notes for the Design" section (verified facts and code
pointers). `design.md` and `tasks.md` not yet written.

To resume in a new session:

> Read `docs/22-project-status.md` and
> `.kiro/specs/connection-model/requirements.md`. I have answered follow-up
> questions 11 to 15 in that file. Review it, then write `design.md`.

Process for this spec: requirements reviewed and approved, then `design.md`
(including the ADR-0008 draft), then `tasks.md`, then the build in one run,
then the real-app test, then docs and one commit message.

# Completed Specs

| Spec | Finished | Notes |
|---|---|---|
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
   dedicated Monitoring connection (`mydba-monitoring`) that samples in the
   background, as part of the `connection-model` spec and ADR-0008.
4. ~~**Target server matrix for 1.0.**~~ Answered 2026-11-29 (MDBA-0024): MySQL
   8.0, 8.4, 9.7 and later (incl. 26.x) with Percona and Aurora variants are
   first-class; MySQL 5.7 and MariaDB are best-effort. Still open: the exact
   Percona and Aurora versions in the CI/test matrix.
5. **Connection model.** Direction agreed 2026-11-29: keep "one server per
   process" from ADR-0002, but use three connections to it, recorded in a new
   ADR-0008: SQL Workspace (`mydba-sqlworkspace`, the user's session, manual
   reconnect only), UI (`mydba-tui`, browser, Administration, autocomplete), and
   Monitoring (`mydba-monitoring`, background sampling). UI and Monitoring
   reconnect automatically and fall back to single-connection mode if they
   cannot. The SQL Workspace shows its session ID; the Process List and the
   lock and transaction tabs mark the tool's sessions. Remaining questions are
   in `.kiro/specs/connection-model/requirements.md` (follow-up questions 11 to
   15).

---

# Decisions Made in This Document

| Date | Decision |
|---|---|
| 2026-11-21 | Adopt Spec-Driven Development for features; small fixes stay in normal chat. See `docs/21-spec-driven-development.md`. |
| 2026-11-21 | Specs live in `.kiro/specs/<kebab-name>/`; project memory lives in the docs, not in chat. |
| 2026-11-29 | Supported servers: MySQL 8.0, 8.4, 9.7+ (incl. 26.x), Percona and Aurora variants first-class; MySQL 5.7 and MariaDB best-effort. See MDBA-0024. |
| 2026-11-29 | The single shared connection is to be replaced by two connections to the same server (Workspace and tool), as its own spec `connection-model` after `error-handling-polish`. Until then the connection guard (error-handling-polish task 12a) keeps the single connection safe. See Open Question 5. |
| 2026-11-29 | `connection-model` requirements: three connections (`mydba-sqlworkspace`, `mydba-tui`, `mydba-monitoring`); the SQL Workspace shows its session ID; the tool's sessions are marked in the Process List and the lock and transaction tabs; UI and Monitoring reconnect automatically; background Monitoring sampling is part of the spec. Goal: run a long statement and use the rest of the tool at the same time. |
| 2026-11-29 | License is MIT (MDBA-0025). Distribution will be a self-contained single-file executable for Linux and macOS, built when 1.0 is ready to ship. README screenshots (PNG) and demo GIFs are added after the product is stable. |
