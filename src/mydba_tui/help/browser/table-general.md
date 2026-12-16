---
summary: "A table at a glance: engine, size, rows, fragmentation, dates."
order: 10
keywords: [table, general, engine, row format, rows, size, data size, index size, free space, fragmentation, auto increment, collation]
related: [browser/schema, browser/table-columns, browser/table-indexes, browser/ddl]
parent: browser/panel
keys: browser
---
# Table: General

## What it is

An overview of one table: engine, size, row estimate, free space, and dates. It tells you how big and how healthy the table is without reading its DDL.

## Using this view

| Field | Meaning |
|---|---|
| `Engine`, `Row Format` | Storage engine and row format |
| `Rows (approx)` | Estimated row count |
| `Avg Row Length` | Average row size in bytes |
| `Data Size`, `Index Size`, `Total Size` | Space used by data, indexes and both |
| `Free Space` | Unused space inside the table file |
| `Fragmentation` | Free space as a share of the total size |
| `Auto Increment` | Next auto-increment value |
| `Collation`, `Create Options` | Default collation and extra create options |
| `Created`, `Updated`, `Checked` | Timestamps of the table |
| `Comment` | The table comment |

{keys}

## DBA notes

- **Why it matters:** size and free space tell you if a table is big or bloated before you open it.
- **Note:** `Rows (approx)` is an InnoDB **estimate**, not `COUNT(*)`. It can be off by tens of percent.
- **Watch for:** `Fragmentation` of 30% or more on a big table: `OPTIMIZE TABLE` or `ALTER TABLE ... ENGINE=InnoDB` rebuilds it and returns space.
- **Watch for:** an `Auto Increment` close to the limit of its column type (`INT` is about 2.1 billion signed).
- **Note:** `Updated` can be empty for InnoDB tables in some versions.
