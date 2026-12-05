# Project Status

> Living document. This is the first thing to read when starting a new session.
> Keep it short and current. Update it whenever a spec starts, finishes, or a
> decision is made.

Last reviewed: 2026-11-21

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
| Polish | Not started |

## Health Snapshot (2026-11-21)

- 79 source files, about 17.7k lines of Python; 44 test files.
- `ruff check`: pass. `mypy src`: pass. `pytest`: 438 passed (468 after `innodb-status`).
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
- **CHANGELOG** has planned sections `0.2.0` to `0.8.0` that no longer match
  how work was delivered (everything is in `[Unreleased]`). Decide the release
  plan, then reconcile (see Open Questions).
- **Docs vs reality:** `docs/17-roadmap.md` still lists "Version 0.x" steps that map to
  finished milestones. Align when the next release is cut.

---

# Backlog (Candidate Specs)

Ordered by suggested priority. Pick one at a time. Each becomes its own spec in
`.kiro/specs/<name>/`.

| # | Candidate | Why | Source doc | Size |
|---|---|---|---|---|
| 1 | `error-handling-polish` | Consistent, DBA-friendly errors for lost connection, permissions, missing sys schema; Milestone 8 | `ROADMAP.md` M8 | M |
| 2 | `performance-and-rendering` | Large result sets, big schemas, startup time, redraw cost; measure first | `ROADMAP.md` M8 | M |
| 3 | `themes-and-config-polish` | Additional themes, configurable colours (`docs/13-configuration.md`) | `docs/13-configuration.md` | S-M |
| 4 | `query-history` | Persist SQL history across sessions; search it | `ROADMAP.md` Future Ideas | M |
| 5 | `search-and-command-palette` | Find objects quickly; central command access | `ROADMAP.md` Future Ideas | M |
| 6 | `monitoring-background-sampling` | Graphs already filled when returning to Monitoring (likely a dedicated sampling connection; touches ADR-0002) | `docs/10-monitoring.md` | L |
| 7 | `release-1-0-readiness` | Stable config and plugin API, single-file executables for Linux and macOS, offline install, cross-platform checks, README screenshots and demo GIFs, docs pass | `docs/14-packaging.md`, `docs/15-plugin-architecture.md` | L |

Suggested order rationale: Polish items that make daily use
better, then larger or architecture-touching items. Item 6 needs a decision
on ADR-0002 before it can be specced.

Not planned (see `ROADMAP.md` Out of Scope): a full IDE, replacing PMM or
Grafana, deployment or migration tooling, automation platform.

---

# Active Spec

`error-handling-polish` in `.kiro/specs/error-handling-polish/`. Stage:
`requirements.md` drafted, approved (all 6 open questions answered). `design.md` and `tasks.md` not yet written.

# Completed Specs

| Spec | Finished | Notes |
|---|---|---|
| `innodb-status` | 2026-11-29 | Administration InnoDB Status tab; `.kiro/specs/innodb-status/`. Also set the supported-server policy (MDBA-0024). |
| (earlier work) | | Work before 2026-11 was delivered without specs; see `CHANGELOG.md` |

---

# Open Questions

Record questions here instead of in chat. Answer them by editing this file.

1. **Release plan.** Do we cut `0.2.0` (or similar) now to capture everything in
   `[Unreleased]`, or keep going to `1.0`? This decides how to fix the
   CHANGELOG planned sections and the `pyproject.toml` version.
2. **Test coverage targets.** UI tests exist; is there a minimum coverage goal
   before 1.0?
3. **Background Monitoring sampling.** Is a second (dedicated) connection
   acceptable, given ADR-0002 "one process, one connection"? If yes, a new ADR
   is required.
4. ~~**Target server matrix for 1.0.**~~ Answered 2026-11-29 (MDBA-0024): MySQL
   8.0, 8.4, 9.7 and later (incl. 26.x) with Percona and Aurora variants are
   first-class; MySQL 5.7 and MariaDB are best-effort. Still open: the exact
   Percona and Aurora versions in the CI/test matrix.

---

# Decisions Made in This Document

| Date | Decision |
|---|---|
| 2026-11-21 | Adopt Spec-Driven Development for features; small fixes stay in normal chat. See `docs/21-spec-driven-development.md`. |
| 2026-11-21 | Specs live in `.kiro/specs/<kebab-name>/`; project memory lives in the docs, not in chat. |
| 2026-11-29 | Supported servers: MySQL 8.0, 8.4, 9.7+ (incl. 26.x), Percona and Aurora variants first-class; MySQL 5.7 and MariaDB best-effort. See MDBA-0024. |
| 2026-11-29 | License is MIT (MDBA-0025). Distribution will be a self-contained single-file executable for Linux and macOS, built when 1.0 is ready to ship. README screenshots (PNG) and demo GIFs are added after the product is stable. |
