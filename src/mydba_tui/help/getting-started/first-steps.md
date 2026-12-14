---
summary: "Connect, move between modules, and find help."
order: 10
keywords: [start, begin, connect, tutorial, basics, profile]
related: [getting-started/modules-and-navigation, getting-started/connections-and-sessions, getting-started/all-keys, connections/profiles]
---
# First steps

## What it is

This page is the shortest way to start with `mydba`: connect, learn the five modules, and find help. `mydba` is a keyboard-first terminal tool for MySQL DBAs. It shows what the server is doing, lets you look into its objects, and runs SQL, with every statement it sends visible in a log.

The five modules:

- **Object Browser** (`B`): what is in the database.
- **Administration** (`A`): sessions, locks, transactions, replication and more.
- **Monitoring** (`M`): a live dashboard.
- **SQL Workspace** (`W`): write and run SQL.
- **Connections** (`C`): choose a server.

## Using this view

1. **Do:** press `C` to open Connection Profiles. Add a profile or pick one.
2. **Do:** connect. The Object Browser opens.
3. **Do:** use the module keys to move around.

| Key | Module |
|---|---|
| `B` | Object Browser |
| `A` | Administration |
| `M` | Monitoring |
| `W` | SQL Workspace |
| `C` | Connections (profiles) |

- **Tip:** `F1` opens help for the part of the screen you are in. `Esc` closes it.
- **Tip:** `Ctrl+F` in help searches every topic; `H` shows the list of all topics.
- **Note:** the footer always shows the keys that work right now.
- **Note:** you can also start with `mydba --profile NAME` to skip the profile screen.

## DBA notes

- **Why it matters:** `mydba` opens three connections to one server, so its own sessions show in the Process List. See [Connections and sessions](getting-started/connections-and-sessions).
- **Note:** supported servers: MySQL 8.0, 8.4, 9.7 and later, with Percona and Aurora variants. MySQL 5.7 and MariaDB are best-effort.
- **Tip:** credentials can come from `.my.cnf` or `.mylogin.cnf` instead of the profile.
