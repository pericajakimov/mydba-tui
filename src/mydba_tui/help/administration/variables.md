---
summary: "All global server variables, with a filter."
order: 80
keywords: [variables, configuration, my.cnf, show variables, set persist, innodb_buffer_pool_size]
related: [administration/status]
parent: administration/panel
keys: administration:table
---
# Variables

## What it is

The server's global variables, as `SHOW GLOBAL VARIABLES` returns them, with a filter. Use it to look up a setting.

## Using this view

Every global variable from `SHOW GLOBAL VARIABLES`, sorted by name.

- **Do:** `/` filters by name or value; `Esc` clears it.
- **Do:** `Enter` opens the full name and value, for long values.
- **Note:** loaded once. `R` reloads.
- **Note:** nothing here changes a setting.

{keys}

## DBA notes

- **Why it matters:** these are the **global** values. A session can have its own, so check with `SHOW SESSION VARIABLES` in the SQL Workspace.
- **Tip:** since MySQL 8.0, `SET PERSIST` changes a variable and keeps it after a restart.
- **Note:** there is no "changed from default" view: MySQL has no reliable list of defaults per version and vendor.
- **Tip:** find a related setting with a word, for example `innodb_buffer` or `timeout`.
