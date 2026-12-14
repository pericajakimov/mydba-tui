---
summary: "One glance: queries, threads, rows and connections."
order: 10
keywords: [overview, queries per second, threads connected, threads running, connections, uptime, rows read, rows written]
related: [monitoring/panel, administration/process-list]
parent: monitoring/panel
keys: monitoring
---
# Monitoring: Overview

## What it is

The one-glance dashboard: how many queries the server runs, how many threads and connections it has, and how many rows InnoDB reads and writes.

## Using this view

| Graph | Meaning |
|---|---|
| **Queries/sec** | Statements the server ran per second |
| **Threads connected** | Open connections |
| **InnoDB rows read/sec** | Rows InnoDB read |
| **InnoDB rows written/sec** | Rows InnoDB inserted, updated or deleted |

The strip shows connections used against the maximum, threads running, and uptime.

{keys}

## DBA notes

- **Why it matters:** the first tab to check when someone says "the database is slow".
- **Watch for:** connections used close to the maximum (`max_connections`), or `Threads_running` far above your CPU count.
- **Watch for:** queries per second drops to near 0 while connections stay high: the server is blocked.
- **Do:** open **Administration** and the **Process List** for who is running what.
- **Note:** a low uptime means a recent restart: counters and graphs start again.
