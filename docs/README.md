# mydba Documentation

Entry point for all project documents. Files are named by topic, with no numbers:
the reading order is in the tables below, and links use the file name.

- **Plan and status** (what is done, what is next): [`../ROADMAP.md`](../ROADMAP.md).
- **What changed, release by release**: [`../CHANGELOG.md`](../CHANGELOG.md).
- **How to install and use the tool**: [`../README.md`](../README.md).

---

# Where to start

| You want to | Read |
|---|---|
| Understand what `mydba` is and why | [`vision.md`](vision.md), then [`philosophy.md`](philosophy.md) |
| See how the code is organised | [`architecture.md`](architecture.md) |
| Contribute code | [`developer-guide.md`](developer-guide.md), [`coding-standards.md`](coding-standards.md), [`../CONTRIBUTING.md`](../CONTRIBUTING.md) |
| Build a new feature | [`spec-driven-development.md`](spec-driven-development.md), then [`../ROADMAP.md`](../ROADMAP.md) |
| Find out why something was decided | [`decision-log.md`](decision-log.md) and [`adr/`](adr/) |
| Look up a key | [`key-reference.md`](key-reference.md) |
| Write or change in-app help | [`help-content-guide.md`](help-content-guide.md) |

---

# Product and design

| Document | Contents |
|---|---|
| [`vision.md`](vision.md) | Purpose, audience and goals |
| [`philosophy.md`](philosophy.md) | The principles behind every decision |
| [`ui-principles.md`](ui-principles.md) | Look, layout, focus and colours |
| [`navigation.md`](navigation.md) | Moving between modules and views |
| [`key-reference.md`](key-reference.md) | Every key, ours and Textual's, kept in line by tests |

# Modules

| Document | Contents |
|---|---|
| [`connection-manager.md`](connection-manager.md) | Profiles, groups, `.my.cnf`, SSL, SSH, reconnect |
| [`object-browser.md`](object-browser.md) | Schema page, object tabs, DDL, dependencies, grants |
| [`administration.md`](administration.md) | Process List, locks, InnoDB Status, Users, Variables, Replication, Performance |
| [`sql-workspace.md`](sql-workspace.md) | Editor, execution, EXPLAIN, formatter, session log |
| [`monitoring.md`](monitoring.md) | Live graphs and background sampling |
| [`export-framework.md`](export-framework.md) | Export formats, interactive and streaming export |
| [`rendering.md`](rendering.md) | How data is shown and copied |
| [`dependencies.md`](dependencies.md) | The dependency analysis engine |

# Architecture and engineering

| Document | Contents |
|---|---|
| [`architecture.md`](architecture.md) | Layers, packages, connections and threads |
| [`security.md`](security.md) | Credentials, passwords, safe defaults |
| [`configuration.md`](configuration.md) | `settings.yaml`, profiles and defaults |
| [`plugin-architecture.md`](plugin-architecture.md) | How the tool can be extended |
| [`coding-standards.md`](coding-standards.md) | Code style, SQL rules, SQL round trips |
| [`developer-guide.md`](developer-guide.md) | Setup, workflow and tooling |
| [`packaging.md`](packaging.md) | Build, distribution and versioning |
| [`credits-and-libraries.md`](credits-and-libraries.md) | Credits, libraries and licences |

# Process and decisions

| Document | Contents |
|---|---|
| [`spec-driven-development.md`](spec-driven-development.md) | How specs are written, built and archived; the release process |
| [`decision-log.md`](decision-log.md) | Architecture and design decisions (`MDBA-NNNN`), append-only |
| [`adr/`](adr/) | Architecture decision records (`ADR-NNNN`) |
| [`help-content-guide.md`](help-content-guide.md) | Rules for the in-app help files |
| [`terminal-test-plan.md`](terminal-test-plan.md) | Terminals to try before 1.0, and the results |

---

# Conventions

- **Names:** a document is named for its topic (`kebab-case.md`). Do not number
  documents: a number is a position, and positions change. Decisions keep their
  own stable ids (`MDBA-NNNN`, `ADR-NNNN`).
- **Links:** use the file name, for example `docs/decision-log.md`.
- **One topic, one place:** the plan and status live only in `ROADMAP.md`. Do not
  repeat them here.
- **New document:** add it to the right table above in the same change.
- **Specs** are not documents of this folder: they are in `.kiro/specs/` (active)
  and `.kiro/specs/_archive/<version>/` (released).
