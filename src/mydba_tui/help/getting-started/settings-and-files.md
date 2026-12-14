---
summary: "Where settings, profiles and logs are, and what each file holds."
order: 70
keywords: [settings, config, yaml, profiles, logs, app.log, sql.log, theme, refresh interval]
related: [getting-started/clipboard-and-terminals, getting-started/messages-and-errors]
---
# Settings and files

## What it is

Where `mydba` keeps its settings, profiles and logs, and which settings you can change.

## Using this view

All files are in `~/.config/mydba/`, on every platform.

| File | Holds |
|---|---|
| `settings.yaml` | Application settings (below) |
| `profiles.yaml` | Connection profiles and profile groups |
| `logs/app.log` | What the app did: connections, screens, timings, errors |
| `logs/sql.log` | Every statement the app sent |

### Settings you may change

| Setting | Meaning |
|---|---|
| `theme` | Colour theme (also in the command palette, `Ctrl+P`) |
| `refresh_interval` | Live refresh in Administration: 5, 10, 30 or 60 seconds (`I` cycles it) |
| `result_format` | Text tables: `mysql` (bordered) or `simple` |
| `clipboard` | `auto`, `osc52`, `local` or `off` |
| `log_level` | Level of `app.log` (`mydba --log-level DEBUG` for one run) |

- **Tip:** edit the files with any editor and restart `mydba`.
- **Note:** `mydba` rewrites `settings.yaml` when it saves a setting.

## DBA notes

- **Why it matters:** `sql.log` shows exactly what the tool ran on your server. Statements from the tool start with the comment `/* mydba */`, so you can find them in the server's logs.
- **Note:** `app.log` holds no SQL text and no row data, and passwords are masked.
- **Watch for:** profiles hold no password unless you store one, and then it is only obfuscated, not encrypted.
