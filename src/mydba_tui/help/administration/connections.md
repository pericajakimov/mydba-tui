---
summary: "Connection counts grouped by user and client host."
order: 20
keywords: [connections, users, hosts, max_connections, pool, threads]
related: [administration/process-list, administration/status]
parent: administration/panel
keys: administration:connections
---
# Connections

## What it is

A count of connections grouped by user and client host. It shows which application or machine uses the connection slots.

## Using this view

One row per `User` and `Host`, with the number of connections. The heaviest source is first.

| Column | Meaning |
|---|---|
| `User` | Account name |
| `Host` | Client address, client port left out, so one source is one row |
| `Connections` | Open connections from that user and host |

- **Note:** built from the same session data as the Process List, counted in memory.
- **Tip:** `/` filters by user or host. `R` reloads; `L` starts live refresh.

{keys}

## DBA notes

- **Why it matters:** shows which application or host uses the connection slots, and whether a pool is too large or leaking.
- **Watch for:** one source with hundreds of connections, or a total close to `max_connections`.
- **Tip:** compare with the status counters `Threads_connected`, `Max_used_connections` and `Aborted_connects` on the **Status** tab.
- **Note:** `max_user_connections` limits one account; `max_connections` limits the server.
