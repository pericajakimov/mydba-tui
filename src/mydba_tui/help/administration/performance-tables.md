---
summary: "Per-table access statistics."
order: 170
keywords: [tables, table statistics, schema_table_statistics, reads, writes, buffer pool, index statistics]
related: [administration/performance-io, administration/performance-indexes]
parent: administration/performance
keys: administration:table
---
# Performance: Tables

## What it is

Access statistics for each table: reads, writes and their latency. It comes from `sys.schema_table_statistics`.

## Using this view

Source: `sys.schema_table_statistics`. One row per table with its fetch, insert, update and delete counts and latency.

- **Do:** `Enter` shows that table's index statistics and its footprint in the InnoDB buffer pool.

{keys}

## DBA notes

- **Why it matters:** finds the hot tables: the ones that take most of the reads or writes.
- **Watch for:** a table with high read latency and a large buffer-pool footprint: it competes for memory.
- **Note:** counters start at server start (or the last summary reset).
