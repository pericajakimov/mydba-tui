# Configuration

## Purpose

The Configuration subsystem manages all application settings that control the behavior of `mydba`.

Configuration is intentionally separated from application logic to make the tool predictable, portable, and easy to maintain.

The primary goal is to provide sensible defaults while allowing users and teams to customize the application where appropriate.

---

# Design Goals

The Configuration subsystem should:

- Be simple.
- Be human-readable.
- Support versioning.
- Separate application settings from connection profiles.
- Be portable across Linux, macOS, and Windows.
- Remain backwards compatible whenever possible.

---

# Configuration Philosophy

Configuration should describe **how the application behaves**, not **what it does**.

Examples include:

- Theme selection
- The Administration live-update refresh interval
- Default export directory
- SQL logging
- Editor preferences

Configuration should never contain application state.

---

# Configuration Categories

Configuration is divided into four independent areas:

- Application Settings
- Connection Profiles
- User-Defined Rules
- Theme Settings

Each category has its own configuration file.

---

# Application Settings

Application settings control global application behavior.

Examples include:

- Default theme
- Administration live-update refresh interval (`refresh_interval`; one of 5,
  10, 30, 60 seconds, cycled in-app with the `I` key and shared by all live
  Administration tabs)
- SQL logging options
- Application logging level
- Table style for text tables and copied text (`result_format`)
- How a copy reaches the clipboard (`clipboard`)
- Default export directory
- Default page size
- Default editor behavior

These settings apply to all connections.

---

# Clipboard and Table Settings

`result_format` is the table style of every table shown or copied as text: the SQL
Workspace results, and the tables in the text copied from any view. Values: `mysql`
(bordered, the default) and `simple` (plain dashes). Grids and detail tables on
screen look the same whatever it says.

`clipboard` decides where the copy key (`G`) puts the text. The app always keeps it
in its own clipboard (`Ctrl+V` pastes it inside `mydba`); the value decides what
else happens.

| Value | What it does | Use it when |
|---|---|---|
| `auto` (default) | Sends the text to the terminal with the OSC 52 escape sequence (the terminal sets the clipboard of the machine it runs on, also when `mydba` runs on a server over ssh or AWS SSM) and writes it with a local tool when one works (`pbcopy` on macOS; `wl-copy`, `xclip` or `xsel` on a Linux desktop with a display). Chooses the message colour from what it can tell about the terminal. | Almost always. |
| `osc52` | OSC 52 only, no local tool. Says that your terminal accepts OSC 52, so the message is green without a check. | You work over ssh or SSM, your terminal accepts OSC 52, and `auto` shows the warning by mistake. |
| `local` | The local tool only; nothing is sent to the terminal. | `mydba` runs on your machine in a terminal that ignores OSC 52 (macOS Terminal, GNOME Terminal). |
| `off` | Nothing leaves `mydba`. | A program on a server must not write to your clipboard. |

A server has no clipboard of its own (no display), so local tools are not tried
there. An unknown value is logged as a warning and treated as `auto`. The terminals
that accept OSC 52, `tmux`, and the other limits are in
[`23-key-reference.md`](23-key-reference.md), Copying.

---

# Connection Profiles

Connection profiles define how to connect to MySQL servers.

Each profile represents exactly one database endpoint.

Typical fields include:

- Connection name
- Group
- Host
- Port
- Username (optional)
- Default database (optional)
- SSL configuration (optional)
- SSH tunnel configuration (optional)

Passwords should not be stored by default.

Connection profiles are described in detail in the **Connection Manager** document.

---

# User-Defined Rules

Certain application behavior is environment-specific.

Examples include:

- User group definitions
- Role classification rules
- Future custom object classifications

These rules are intentionally separated from application code so they can be adapted without modifying the program.

The initial implementation focuses on user grouping rules used by the development team.

---

# Theme Settings

The application uses Textual's built-in theme system.

The active theme is selected via the `theme` setting in `settings.yaml`.

Available themes include:

- `textual-dark` — Textual default dark theme (default)
- `textual-light` — Textual default light theme
- `nord` — Nord color scheme
- `dracula` — Dracula color scheme
- `gruvbox` — Gruvbox color scheme
- `catppuccin-mocha` — Catppuccin dark variant
- `catppuccin-latte` — Catppuccin light variant
- `solarized-dark` — Solarized dark
- `solarized-light` — Solarized light
- `tokyo-night` — Tokyo Night
- `monokai` — Monokai
- `rose-pine` — Rosé Pine

Users can also switch themes at runtime using the Textual command palette (Ctrl+P).

Future versions will include a custom MySQL-aware syntax highlighting theme for the SQL Workspace editor.

Themes never modify application behavior.

---

# Configuration Storage

Configuration files are stored as YAML.

YAML was chosen because it:

- Is human-readable
- Supports comments
- Is easy to edit manually
- Works well with version control
- Is widely understood by DBAs and engineers

The configuration directory contains:

- `settings.yaml` — Application settings
- `profiles.yaml` — Connection profiles
- `logs/app.log` — Application log (internal events, errors, debug)
- `logs/sql.log` — SQL log (every query executed against the server)

---

# Default Configuration

The application should start successfully using only default settings.

A first-time user should not be required to configure the application before connecting to a database.

---

# First-Time Experience

If no configuration exists:

- Create default application settings automatically.
- Present an empty profile list.
- Allow the user to create a new profile.
- Allow direct connection using command-line options or existing MySQL configuration files.

The absence of configuration should never prevent the application from starting.

---

# Settings Screen

`mydba` provides a dedicated Settings screen.

This screen allows modification of application configuration without manually editing configuration files.

Typical settings include:

- Theme
- Logging
- Administration live-update refresh interval
- Export defaults
- Editor preferences

Additional settings may be added in future versions.

---

# Profile Groups

Profile groups (name, colour, order) are part of the connection profile data and
are stored in `profiles.yaml` under the `profile_groups` key, not in
`settings.yaml`. Each profile has a `group` field with the group name. They are
managed with **g** in the Connection Profiles screen. The format, the colour
rules, and the defaults (DEV, QA, STAGE, PROD) are in
`docs/05-connection-manager.md` (Profile Groups).

---

# Logging Configuration

Two independent logging systems are configured via `settings.yaml`:

## Application Log

- File: `~/.config/mydba/logs/app.log`
- Controlled by: `log_level` setting (DEBUG, INFO, WARNING, ERROR). Default for
  new settings files: `INFO`.
- Every line has the form
  `time [LEVEL] run-id thread-name logger: message`. The run id (6 characters)
  is new for each start, so one run can be found with `grep`.
- Levels:

  | Level | Records |
  |---|---|
  | `ERROR` | Unclassified errors with a traceback, and crashes |
  | `WARNING` | Also handled errors, UI stalls (longer than 250 ms), tool limits not applied |
  | `INFO` (default) | Also run start and stop, environment, connect, disconnect, reconnect, screen changes with `elapsed_ms`, slow (500 ms and more) or failed loads, kill, export, settings save, theme, live-update and interval changes |
  | `DEBUG` | Also every load (start and finish, with source, role, rows, duration), tab switches, worker start and finish, Monitoring ticks, screen unmounts, and the UI thread stack during a stall |

- `mydba --log-level LEVEL` (DEBUG, INFO, WARNING, ERROR; any case) overrides
  `log_level` for one run. It is never written to `settings.yaml`. The start
  block says whether the level came from the command line or the settings.
- The file is not rotated; it grows. Rotation with a configurable size is
  planned if it turns out to be needed. The thresholds (slow load 500 ms, stall
  250 ms) are constants for now and become settings with the settings editor.
- Load source names (for example `administration.locks`) are the same as in the
  SQL log, so the two files can be matched by source and time.
- The application log never contains SQL or data. Handled errors are one line each:
  `source=… category=… errno=… sqlstate=… message=…` (password-like patterns
  masked). Unclassified errors and uncaught exceptions, including in worker
  threads, are written with a traceback.
- Uses Python's standard logging framework

## SQL Log

- File: `~/.config/mydba/logs/sql.log`
- Controlled by: `sql_log_enabled` setting (true/false)
- Contains every SQL statement executed against the server
- Format: `timestamp | duration | source | sql`
- SQL is collapsed to one line per entry for grep-friendly output; comments, version comments and hints are kept, and `///` marks where a `--` or `#` comment ends

SQL logging is enabled by default to ensure complete transparency of generated SQL.

---

# Export Configuration

Global export settings may include:

- Default export directory
- Preferred export format
- CSV delimiter options
- Text encoding

Individual exports may override these defaults when necessary.

---

# Monitoring Configuration

Monitoring settings may include:

- Refresh interval
- Graph history length
- Enabled widgets

The Monitoring module should continue functioning with sensible defaults if these settings are absent.

---

# Editor Configuration

The SQL editor may expose configurable behavior such as:

- Tab width
- Indentation
- Line wrapping
- Preferred SQL formatting options

Autocomplete and advanced editor features may introduce additional settings in future versions.

---

# Compatibility

Configuration changes should preserve backwards compatibility whenever practical.

If configuration formats evolve, the application should migrate older configurations automatically whenever possible.

---

# Configuration Directory

All configuration files are stored in:

```
~/.config/mydba/
```

This path is used consistently on all supported platforms:

- Linux: `~/.config/mydba/`
- macOS: `~/.config/mydba/`
- Windows: `C:\Users\<username>\.config\mydba\`

The decision to use a single path across platforms simplifies documentation, tooling, and portability for DBAs who work across multiple systems.

---

# Portability

Configuration should work consistently on:

- Linux
- macOS
- Windows

Platform-specific behavior should be minimized.

---

# Future Enhancements

Possible future additions include:

- Multiple named configuration sets
- Environment-specific settings
- Team-wide shared configuration
- Import and export of settings
- Configuration validation
- Plugin-specific configuration

These additions should integrate without changing the existing configuration model.

---

# Design Principles

The Configuration subsystem follows these principles:

- Simple defaults.
- Human-readable configuration.
- Clear separation of responsibilities.
- Portable across supported platforms.
- Easy to customize.
- Backwards compatible.
- Predictable behavior.


---

# Color Customization (Future)

The application uses a fixed color scheme for SQL syntax highlighting and query result rendering.

A future enhancement will allow users to override these colors via configuration files in `~/.config/mydba/`.

## Result Colors

File: `~/.config/mydba/results_theme.yaml`

Overrides colors used for query result display:

```yaml
# Result cell colors (hex values)
null: "#666666"
integer: "#b5cea8"
decimal: "#d7ba7d"
string: "#ce9178"
date: "#4ec9b0"
binary: "#c586c0"
border: "#555555"
json_key: "#569cd6"
json_string: "#ce9178"
json_number: "#b5cea8"
json_bool: "#7daf9c"
```

## SQL Syntax Colors

File: `~/.config/mydba/sql_theme.yaml`

Overrides colors used for SQL syntax highlighting in DDL views, body sections, and the SQL Workspace editor:

```yaml
# SQL syntax colors (hex values)
keyword: "#c586c0"
flow_control: "#569cd6"
data_type: "#4ec9b0"
function: "#dcdcaa"
string: "#ce9178"
number: "#b5cea8"
comment: "#6a9955"
operator: "#cccccc"
identifier: "#9cdcfe"
constant: "#7daf9c"
```

## Behavior

- If the file does not exist, built-in defaults are used.
- Only specified keys are overridden; missing keys fall back to defaults.
- Invalid color values are ignored (defaults used instead).
- Changes take effect on next application start.
- Deleting the file resets to defaults.
