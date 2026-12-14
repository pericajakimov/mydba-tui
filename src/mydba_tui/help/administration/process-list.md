---
summary: "Live list of sessions: who is connected and what each one is running."
order: 10
keywords: [sessions, threads, processlist, kill, slow query, sleep, connections]
related: [administration/process-list-detail, administration/transactions, administration/innodb-locks, administration/connections, guides/find-blocking-transaction]
parent: administration/panel
keys: administration:processlist
---
# Process List

## What it is

A live list of every session on the server: who is connected, from where, and what each one is running now. It is the same information as `SHOW FULL PROCESSLIST`, but filterable and with the full query one key away.

## Using this view

One row per session, longest running first. Select a row and press `Enter` for the full details and the whole query.

| Column | Meaning |
|---|---|
| icon | `▶` your SQL Workspace session, `◆` a `mydba` UI or Monitoring session, grey circle for others |
| `Id` | Connection id (the number `KILL` takes) |
| `User`, `Host` | Account and client host (client port left out) |
| `db` | Default database of the session |
| `Command` | `Query`, `Sleep`, `Connect`, ... (`Sleep` rows are dimmed) |
| `Time` | Seconds in the current state |
| `State` | What the thread is doing now |
| `Program` | Client program name, when the server reports it |
| `Info` | The statement, cut at 80 characters |

- **Tip:** the list loads once. `R` reloads it; `L` starts live refresh, `I` sets the interval.
- **Tip:** `/` filters by user, host, database, state or query text; `Esc` clears the filter.
- **Tip:** `H` hides sleeping sessions; `T` sends the selected query to the SQL Workspace.
- **Do:** `K` kills the connection, `Q` kills only its running query. Both ask first.

{keys}

## DBA notes

- **Why it matters:** the first place to look when the server is slow, connections pile up or a query will not finish.
- **Watch for:** a high `Time` on a `Query` row. Open its details and check the `State`.
- **Watch for:** many `Sleep` rows with a large `Time` mean an application that does not close connections, or idle sessions that may hold a transaction open.
- **Why it matters:** an idle session inside a transaction blocks others without showing a running query. Check **Transactions**, then **InnoDB Locks**.
- **Note:** on MySQL 8.0 and later (also Percona and Aurora v3) the list comes from `performance_schema.processlist`; on MariaDB from `information_schema.PROCESSLIST`. `Program` is read from `performance_schema.session_connect_attrs`.
- **Note:** killing a session that is changing many rows makes InnoDB roll the work back, which can take as long as the work did.
