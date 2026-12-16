# Credits and Libraries

This document credits the projects that inspired `mydba`, and lists every
library it uses. Keep it current when `pyproject.toml` changes.

---

# Inspiration

The look and feel of `mydba` is graphically inspired by two terminal
applications. This is inspiration only. **No code from either project is used.**

| Project | What it is | Link |
|---|---|---|
| Dolphie | A real-time MySQL monitoring TUI | <https://github.com/charles-001/dolphie> |
| Harlequin | A SQL IDE for the terminal | <https://harlequin.sh>, <https://github.com/tconbeer/harlequin> |

Thank you to their authors and contributors for showing what a terminal
database tool can be.

---

# Runtime Libraries

Declared in `pyproject.toml` under `dependencies`. Versions are the minimums
required; the "Tested with" column is what the development environment had when
this document was written (2026-12-07).

| Library | Minimum | Tested with | Licence | Used for | Link |
|---|---|---|---|---|---|
| Textual (`textual[syntax]`) | 0.80.0 | 8.2.8 | MIT | The whole terminal UI: screens, widgets, themes, key bindings, workers, the SQL editor (`TextArea`). The `syntax` extra brings tree-sitter and its grammars; SQL highlighting no longer uses them (it uses `utils/sql_tokens.py`), so the extra can be reviewed in `full-code-review` | <https://github.com/Textualize/textual> |
| Rich | 13.7.0 | 15.0.0 | MIT | Text styling and markup, tables and renderables inside Textual widgets | <https://github.com/Textualize/rich> |
| mysql-connector-python | 9.0.0 | 9.7.0 | GPL-2.0 with the FOSS License Exception | The MySQL driver for all three connections (SQL Workspace, UI, Monitoring) | <https://github.com/mysql/mysql-connector-python> |
| PyYAML | 6.0 | 6.0.3 | MIT | Reading and writing `settings.yaml` and the connection profiles | <https://github.com/yaml/pyyaml> |
| Paramiko | 3.0.0 | 5.0.0 | LGPL-2.1 | SSH tunnels for connection profiles | <https://github.com/paramiko/paramiko> |
| sqlglot | 26.0.0 | 30.14.0 | MIT | SQL parsing with the MySQL dialect: the dependency graph (`docs/19-dependencies.md`) and the SQL formatter (`docs/08-sql-workspace.md`) | <https://github.com/tobymao/sqlglot> |

## Libraries Brought In By The Runtime Libraries

Not declared by `mydba`, installed with Textual: `markdown-it-py`,
`mdit-py-plugins`, `platformdirs`, `Pygments`, `typing-extensions`, and (from
the `syntax` extra) `tree-sitter` with its language grammars. They keep their
own licences; use `pip show <name>` or `pip-licenses` for the full list.

Everything else `mydba` imports is from the Python standard library
(`argparse`, `configparser`, `csv`, `dataclasses`, `json`, `logging`, `queue`,
`threading`, `xml`, and so on).

---

# Development Libraries

Declared in `pyproject.toml` under `[project.optional-dependencies] dev`.
Installed by `make install-dev`. Not shipped with the application.

| Library | Minimum | Tested with | Licence | Used for | Link |
|---|---|---|---|---|---|
| pytest | 8.0.0 | 9.1.1 | MIT | Test runner (`make test`) | <https://github.com/pytest-dev/pytest> |
| pytest-cov | 5.0.0 | 7.1.0 | MIT | Test coverage | <https://github.com/pytest-dev/pytest-cov> |
| pytest-xdist | 3.6.0 | 3.9.0 | MIT | Runs the tests in parallel (`make test`) | <https://github.com/pytest-dev/pytest-xdist> |
| Ruff | 0.5.0 | 0.15.22 | MIT | Linting and formatting (`make lint`, `make format`) | <https://github.com/astral-sh/ruff> |
| mypy | 1.10.0 | 2.3.0 | MIT | Strict type checking (`make typecheck`) | <https://github.com/python/mypy> |
| types-PyYAML | 6.0 | 6.0.12.20260518 | Apache-2.0 | Type stubs for PyYAML | <https://github.com/python/typeshed> |

---

# Licence Notes

`mydba` is MIT (`LICENSE.md`). Points to check before the 1.0 release and the
single-file executables (`release-1-0-readiness`):

- **mysql-connector-python** is GPL-2.0 with the Oracle FOSS License Exception,
  which allows use together with software under licences such as MIT. Re-read
  the exception text in the connector's own licence file before shipping a
  bundled executable.
- **Paramiko** is LGPL-2.1. Decision (2026-12-07): keep it. Using it as a
  library does not change the MIT licence of `mydba`; the LGPL only covers
  Paramiko's own code. Conditions when distributing:
  - keep Paramiko's copyright and licence notice, and include the LGPL text;
  - say in the documentation that `mydba` uses Paramiko, with a link to its
    source;
  - do not modify Paramiko; if it is ever patched, the patch must be published
    under LGPL;
  - the user must be able to replace Paramiko with another version. A normal
    `pip install` meets this. For the single-file executable, prefer a build
    that keeps Paramiko as a separate, replaceable file (for example a
    PyInstaller "onedir" build), or document how to rebuild with another
    version. Decide this in `release-1-0-readiness`.
- **Alternatives considered (2026-12-07):** no Python SSH library with a
  permissive licence does the same job (asyncssh is EPL-2.0, ssh2-python and
  ssh-python are LGPL, sshtunnel and Fabric depend on Paramiko). The only way
  out is to start the system `ssh` program for the tunnel, which was not chosen
  because of process handling and the password option. It can be revisited as a
  small spec if needed.
- A bundled executable must include the licence notices of all libraries it
  contains, including the indirect ones above.

The licence column was read from the installed package metadata, not from a
legal review.

---

# Maintenance

- Add a row here in the same change that adds or removes a dependency in
  `pyproject.toml`.
- The dependency analysis engine (`docs/19-dependencies.md`) is about SQL object
  dependencies, not about libraries.
