---
summary: "Reads against writes, network traffic, slow queries and connection errors."
order: 30
keywords: [throughput, select, writes, network, bytes, slow queries, aborted connects, connection errors, com_select]
related: [monitoring/overview, administration/status]
parent: monitoring/panel
keys: monitoring
---
# Monitoring: Throughput

## What it is

What the server does and how much it moves: reads against writes, and network traffic, plus slow queries and connection errors.

## Using this view

| Graph | Meaning |
|---|---|
| **SELECT/sec** | `SELECT` statements per second |
| **Writes/sec** | `INSERT`, `UPDATE` and `DELETE` statements per second |
| **Bytes received/sec** | Network traffic from clients |
| **Bytes sent/sec** | Network traffic to clients |

The strip shows total bytes in and out, slow queries, aborted connects and connection errors.

{keys}

## DBA notes

- **Why it matters:** shows the read and write mix, and the load on the network.
- **Note:** SELECT and writes come from the `Com_*` counters, so they count **statements**, not rows.
- **Watch for:** bytes sent far above the usual: a query that returns too much data.
- **Watch for:** growing `Aborted_connects`: bad passwords, or clients that disconnect while connecting.
- **Note:** `Slow_queries` counts statements over `long_query_time`, whether or not the slow log is on.
