---
summary: "Indexes with columns, type, cardinality, selectivity and size."
order: 30
keywords: [indexes, primary, unique, cardinality, selectivity, invisible, btree, fulltext, spatial, index size]
related: [browser/table-columns, administration/performance-indexes]
parent: browser/panel
keys: browser
---
# Table: Indexes

## What it is

A listing of all indexes on the table. It shows the columns of each index, its type, how many distinct values it has (cardinality) and how selective that is, and its size.

## Using this view

One block per index, `PRIMARY` first.

| Part | Meaning |
|---|---|
| Name | `PRIMARY`, `UNIQUE name`, or the name |
| `(BTREE)` and the like | Index type: `BTREE`, `HASH`, `FULLTEXT`, `SPATIAL` |
| `INVISIBLE` | The optimizer ignores the index |
| `Columns` | Indexed columns, or the expression of a functional index |
| `Cardinality` | Estimated number of distinct values, with the selectivity against the row count |
| `Size` | Index size, when `mysql.innodb_index_stats` has it |
| `Comment` | The index comment |

- **Watch for:** a yellow **low** next to selectivity: below 1% on a non-primary index.

{keys}

## DBA notes

- **Why it matters:** an index helps only if it narrows the rows. Low selectivity means it is rarely worth using.
- **Note:** cardinality is an estimate from sampled pages. `ANALYZE TABLE` refreshes it.
- **Tip:** for the order of columns in a composite index, put the most selective one the queries filter on first.
- **Tip:** to test dropping an index, make it `INVISIBLE` first; you can bring it back at once.
- **Note:** see **Performance, Indexes** for indexes that no statement has used.
