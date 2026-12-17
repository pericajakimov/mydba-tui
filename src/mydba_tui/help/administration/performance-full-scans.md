---
summary: "Statements that scan a table without using an index."
order: 190
keywords: [full scans, full table scan, statements_with_full_table_scans, no index, explain]
related: [administration/performance-top-queries, administration/performance-indexes]
parent: administration/performance
keys: administration:topqueries
---
# Performance: Full Scans

## What it is

Statements that scanned a table without using an index. It comes from `sys.statements_with_full_table_scans`.

## Using this view

Source: `sys.statements_with_full_table_scans`. Statement digests that scanned a table without an index.

- **Do:** `Enter` opens the normalized statement and a sample, like **Top Queries**.
- **Do:** `T` sends the statement to the SQL Workspace to run `EXPLAIN`.
- **Note:** the statement is highlighted as SQL, shown on one line and cut to about 60 characters. `Enter` shows the full text.

{keys}

## DBA notes

- **Why it matters:** a full scan of a big table is slow and loads the buffer pool.
- **Note:** a full scan of a tiny table is fine; the optimizer prefers it. Look at the rows examined.
- **Do:** run `EXPLAIN`, then add or change an index, or rewrite the statement.
