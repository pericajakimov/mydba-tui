---
summary: "Find the statements that cost the most, and check why."
order: 30
keywords: [slow queries, top queries, tuning, explain, digest, full scan, index, rows examined]
related: [administration/performance-top-queries, administration/performance-full-scans, administration/performance-indexes, workspace/explain-menu, administration/process-list]
---
# Find the slowest queries

## What it is

The server is slow and you want to know which statements to tune first. This guide goes from the biggest total cost to the cause.

## Using this view

1. **Do:** open **Administration**, then **Performance** and **Top Queries** (`A`).
2. **Do:** read the first rows: they cost the most **total** time. Check executions, average and maximum latency.
3. **Do:** compare rows examined with rows sent. A big gap is a missing or poor index.
4. **Do:** press `Enter` to read the full statement and a sample with real values.
5. **Do:** press `T` to open it in the SQL Workspace, then run `EXPLAIN` (`F6`).
6. **Do:** check **Full Scans** for statements that read a table without an index.
7. **Do:** after a change, come back and compare. Digests count since the server started or since a reset.

- **Tip:** a statement that runs a million times at 1 ms can cost more than one that runs once at 5 s.
- **Tip:** in **Process List**, `Time` shows what is slow right now.

## DBA notes

- **Why it matters:** total time shows where tuning pays most.
- **Watch for:** temporary tables on disk and full scans in the same row: sorts or joins without an index.
- **Note:** statements in these views are normalized: the same shape with different values is one row.
- **Note:** turn on the slow query log (`slow_query_log`, `long_query_time`) when you need single slow runs, not totals.
- **Watch for:** an "unused" index in **Indexes** may serve a rare report. Do not drop on one look.
