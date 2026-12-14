---
summary: "Partitioning method, expression and per-partition size."
order: 40
keywords: [partitions, partitioned, range, list, hash, key, partition expression, rows, size]
related: [browser/ddl, browser/table-general]
parent: browser/panel
keys: browser
---
# Table: Partitions

## What it is

How the table is partitioned: the method, the expression, and the rows and size of each partition.

## Using this view

A non-partitioned table says **Table is not partitioned.**

| Part | Meaning |
|---|---|
| Method | `RANGE`, `LIST`, `HASH` or `KEY` |
| Expression | The partitioning expression |
| `Partition` | Partition name |
| `Description` | Range boundary or list values |
| `Rows`, `Data`, `Index`, `Total` | Row count and sizes of each partition |

{keys}

## DBA notes

- **Why it matters:** uneven partitions mean the key is a poor split, or the newest partition holds all the writes.
- **Tip:** the `PARTITION BY` clause is in **DDL**, shown as a version comment (`/*!50100 ... */`) in `SHOW CREATE TABLE`.
- **Note:** counts and sizes come from `information_schema.partitions` and are estimates for InnoDB.
- **Watch for:** a `RANGE` table with no `MAXVALUE` partition: inserts fail when the last range is full.
