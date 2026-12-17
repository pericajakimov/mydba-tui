# mydba-tui

> A keyboard-first, terminal-native MySQL DBA productivity tool.

[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE.md)
![Python 3.12+](https://img.shields.io/badge/python-3.12%2B-blue.svg)
![MySQL 8.0 | 8.4 | 9.x](https://img.shields.io/badge/MySQL-8.0%20%7C%208.4%20%7C%209.x-orange.svg)

`mydba` is a terminal user interface for MySQL database administrators who work
over SSH on Linux servers or in a local terminal. It does not replace the MySQL
client or MySQL Shell. It removes the repetitive parts of daily work (browsing
metadata, checking sessions and locks, watching a server) while keeping the
familiar DBA workflow, and it never hides the SQL it runs.

<!-- SCREENSHOTS: hero image goes here once captured (assets/screenshots/). -->

---

## Why mydba

- **Keyboard-first.** Every screen is reachable and usable without a mouse.
- **Transparent SQL.** Application queries are tagged `/* mydba */` and written to a SQL log.
- **Metadata-first.** Browse schemas, tables, DDL, indexes, grants, and dependencies without writing metadata queries.
- **Read-only by default.** Destructive actions such as `KILL` need confirmation.
- **One process, one server.** Three connections to it keep your SQL session separate from the tool's own queries, so a long statement never blocks the rest.
- **Offline friendly.** Built for secured production environments.

---

## Screenshots

Screenshots will be added here.

---

## Features

| Area | What you get |
|---|---|
| **Object Browser** | Schemas, tables, views, procedures, functions, events, and triggers, each with info, DDL, columns, indexes, partitions, grants, dependencies, statistics, and sample data. A schema page shows size, collation, objects, the largest tables, findings that name the tables concerned (no primary key, other collation, fragmentation, auto increment close to its limit) and who has which grants, read once for all schemas after connect. |
| **SQL Workspace** | Editor with syntax highlighting and autocomplete, run a selection or a script, multiple result sets, `\G`-style vertical output, JSON formatting, `EXPLAIN`, formatter, and a session SQL log. |
| **Administration** | Process List, Connections, Transactions, InnoDB Locks, Metadata Locks, InnoDB Status, Users, Variables, Status, Replication (a lag graph with one line per channel, a tab per channel, findings that name the channel, the clients that read the binary log, readable GTID sets), and Performance (sys schema diagnostics). Filterable, with opt-in live updates. |
| **Monitoring** | A lightweight live dashboard (Overview, InnoDB, Throughput, Locks) with fixed 30-minute graphs that keep filling in the background. Not a replacement for PMM or Grafana. |
| **Export** | Ten formats (CSV, CSV with semicolons, TSV, SQL INSERT, batched SQL INSERT, JSONL, JSON, XML, HTML, Markdown), exporting the last result or streaming a query straight to a file. New formats plug in. |
| **Connections** | Profiles with SSL, SSH tunnels, `.my.cnf`, and `.mylogin.cnf`, plus reconnect (automatic for the tool's own connections). |
| **Help** | `F1` opens a help browser at the topic for the part of the screen you are in: what it is, how to use it, and DBA notes. Home page, next and previous, history, and search. 72 topics and four DBA guides, written as Markdown files you can edit. |

Details for each area are in [`docs/`](docs/README.md), the documentation index.

---

## Supported servers

First-class:

- Oracle MySQL 8.0, 8.4 (LTS), 9.7, and later (including the future 26.x series)
- Percona Server for MySQL and Percona XtraDB Cluster (PXC), all variants
- AWS Aurora MySQL, all variants

Best-effort (connects and degrades gracefully, not tested or designed for): MySQL 5.7 and earlier, MariaDB.
See [`docs/decision-log.md`](docs/decision-log.md) (MDBA-0024).

Development runs on macOS; deployment targets Ubuntu 24.04.

---

## Quick start

Requires Python 3.12 or newer.

```bash
git clone https://github.com/pericajakimov/mydba-tui.git
cd mydba-tui
python3 -m venv .venv
source .venv/bin/activate
pip install .
mydba
```

Connect with familiar `mysql`-style options, or pick a saved profile from the
connection screen:

```bash
mydba -h 127.0.0.1 -P 3306 -u root -p
mydba --help
mydba --log-level debug   # more detail in ~/.config/mydba/logs/app.log, this run only
```

A self-contained single-file executable for Linux and macOS is planned for the
first release.

### Keys to know

| Key | Action |
|---|---|
| `B` `A` `M` `W` `C` | Go to the Object Browser, Administration, Monitoring, SQL Workspace, Connections (the same letters on every module) |
| `X` | Reconnect (Object Browser, Administration, Monitoring; in the SQL Workspace it is in the `F2` menu) |
| `F1` | Help for the part of the screen you are in: a help browser with every topic, next and previous, history and search (`Ctrl+F`) |
| `F4` | Switch focus between the two parts of a screen (editor and results, tree and details) |
| `G` / `F` | Copy what is shown / save it to a file (grids, tabs, detail views, the Workspace results). In the SQL editor: `Ctrl+G` copies the SQL, `Ctrl+S` saves it |
| `Ctrl+N` | Dismiss messages (for example "statement finished", which stays until dismissed) |
| `Ctrl+P` | Command palette (colour themes) |
| `F10` | Exit |

In the SQL Workspace: `F5` runs, `F6` explains (tree, JSON, analyze), `F3`
formats, `F9` cancels, `F7` / `F8` show the editor / the results full screen, and
`F2` opens a menu with export, clear, row limit, session log and reconnect.
In live Administration and Monitoring tabs, `R` refreshes, `L` toggles live
updates, and `I` cycles the interval; `K` and `Q` kill a connection or a query
in the Process List. Letter keys work in both cases. The footer shows the keys
for the current screen, and every key is listed in
[`docs/key-reference.md`](docs/key-reference.md).

---

## Documentation

| Document | Contents |
|---|---|
| [`docs/vision.md`](docs/vision.md), [`docs/philosophy.md`](docs/philosophy.md) | Vision and design philosophy |
| [`docs/architecture.md`](docs/architecture.md) | Architecture |
| [`docs/navigation.md`](docs/navigation.md) | Navigation |
| [`docs/key-reference.md`](docs/key-reference.md) | Every key, ours and Textual's |
| [`docs/connection-manager.md`](docs/connection-manager.md) | Connection profiles |
| [`docs/object-browser.md`](docs/object-browser.md) | Object Browser |
| [`docs/administration.md`](docs/administration.md) | Administration tabs |
| [`docs/sql-workspace.md`](docs/sql-workspace.md) | SQL Workspace |
| [`docs/monitoring.md`](docs/monitoring.md) | Monitoring |
| [`docs/export-framework.md`](docs/export-framework.md) | Export framework |
| [`docs/decision-log.md`](docs/decision-log.md) | Decisions |
| [`docs/help-content-guide.md`](docs/help-content-guide.md) | How to write and keep the in-app help |
| [`docs/credits-and-libraries.md`](docs/credits-and-libraries.md) | Credits and the libraries used |
| [`ROADMAP.md`](ROADMAP.md), [`CHANGELOG.md`](CHANGELOG.md) | Roadmap and changes |
| [`CONTRIBUTING.md`](CONTRIBUTING.md) | How to contribute |

---

## Project status

Version 0.9.0 (Daily Use, released 2026-12-14). Milestones 1 to 7 (foundation, connection
manager, Object Browser, SQL Workspace, Administration, Monitoring, Export) are implemented,
and Polish is partly done. What changed is in [`CHANGELOG.md`](CHANGELOG.md); the path to 1.0
is in [`ROADMAP.md`](ROADMAP.md).

---

## Credits

The look of `mydba` is graphically inspired (inspiration only, no code from
them is used) by [Dolphie](https://github.com/charles-001/dolphie) and
[Harlequin](https://harlequin.sh). It is built on
[Textual](https://github.com/Textualize/textual),
[Rich](https://github.com/Textualize/rich),
[mysql-connector-python](https://github.com/mysql/mysql-connector-python),
[PyYAML](https://github.com/yaml/pyyaml),
[Paramiko](https://github.com/paramiko/paramiko), and
[sqlglot](https://github.com/tobymao/sqlglot). The full list, with licences, is
in [`docs/credits-and-libraries.md`](docs/credits-and-libraries.md).

---

## License

MIT. See [`LICENSE.md`](LICENSE.md).
