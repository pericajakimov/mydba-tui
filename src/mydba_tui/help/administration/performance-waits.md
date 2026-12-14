---
summary: "Global wait events ranked by latency."
order: 150
keywords: [waits, wait events, waits_global_by_latency, mutex, io wait, lock wait, latency]
related: [administration/performance-io, administration/performance]
parent: administration/performance
keys: administration:table
---
# Performance: Waits

## What it is

The wait events the server spends its time on, ranked by total latency. It comes from `sys.waits_global_by_latency`.

## Using this view

Source: `sys.waits_global_by_latency`. One row per wait event with its count and time.

- **Do:** `Enter` breaks one wait event down by user and by host.

{keys}

## DBA notes

- **Why it matters:** shows what the server waits for in total: disk, locks, mutexes, network.
- **Watch for:** one wait event with a time far above the others. Search its name in the MySQL manual.
- **Note:** idle waits are left out by the `sys` view, so the list is about work, not about idle time.
- **Note:** needs wait instruments enabled in `performance_schema`; if rows are missing, they may be off.
