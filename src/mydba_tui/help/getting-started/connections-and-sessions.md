---
summary: "The three connections mydba opens, and how to tell them apart."
order: 40
keywords: [connection, session, three connections, program_name, reconnect, kill, monitoring, workspace]
related: [administration/process-list, getting-started/messages-and-errors]
---
# Connections and sessions

## What it is

`mydba` connects to one server and opens three connections to it. Each has its own job, so a long statement in the SQL Workspace never blocks the rest of the tool, and the tool's own queries never run inside your transaction.

## Using this view

`mydba` connects to **one server** and opens **three connections** to it:

| Connection | `program_name` | Used for |
|---|---|---|
| SQL Workspace | `mydba [sql workspace]` | Your statements. This is your session. |
| UI | `mydba [tui]` | Object Browser, details, kills, autocomplete |
| Monitoring | `mydba [monitoring]` | Background sampling and Administration data |

- **Note:** in session lists the tool's sessions have a mark: `▶` your Workspace session, `◆` the UI and Monitoring sessions, a grey circle for all others.
- **Do:** press `X` to reconnect. It drops all three connections and opens new ones.
- **Note:** the UI and Monitoring connections reconnect by themselves. The Workspace connection reconnects only when you ask, because it carries your transaction and session settings.
- **Tip:** `F9` cancels the running statement in the SQL Workspace.

## DBA notes

- **Why it matters:** the tool's queries never run inside your transaction and never wait long behind your locks.
- **Note:** the UI and Monitoring connections set `lock_wait_timeout` 5 s, `innodb_lock_wait_timeout` 5 s and `max_execution_time` 10 s.
- **Watch for:** the UI and Monitoring sessions cannot be killed from `mydba`. Killing your Workspace session rolls back its open transaction.
- **Note:** if the UI connection cannot be kept, `mydba` falls back to one shared connection.
