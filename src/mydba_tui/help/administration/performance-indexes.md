---
summary: "Indexes with no recorded use: candidates to drop."
order: 180
keywords: [indexes, unused indexes, schema_unused_indexes, redundant indexes, drop index]
related: [administration/performance-tables, administration/performance-top-queries]
parent: administration/performance
keys: administration:table
---
# Performance: Indexes

## What it is

Indexes that no statement has used since the server started. They are candidates to drop. It comes from `sys.schema_unused_indexes`.

## Using this view

Source: `sys.schema_unused_indexes`. Indexes that no statement has used since the server started.

- **Do:** `Enter` lists **redundant indexes** of that table, each with a ready `DROP INDEX` statement.
- **Note:** nothing is executed here. Copy the statement with `G` and run it in the SQL Workspace.

{keys}

## DBA notes

- **Watch for:** "unused" means unused **since the last restart**. An index for a monthly report looks unused in a week. Wait for a full business cycle.
- **Watch for:** indexes that enforce `UNIQUE` or a foreign key are needed even if no query reads them.
- **Why it matters:** each index costs space and slows writes.
- **Tip:** drop in a quiet period; on MySQL 8.0 you can first make an index `INVISIBLE` to test the effect and bring it back fast.
