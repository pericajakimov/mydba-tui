---
summary: "Columns with type, nullability, key and extra."
order: 20
keywords: [columns, data type, nullable, key, primary key, unique, auto_increment, default]
related: [browser/table-indexes, browser/ddl]
parent: browser/panel
keys: browser
---
# Table: Columns

## What it is

A list of all columns of the table, with type, nullability, key and extra attributes.

## Using this view

| Column | Meaning |
|---|---|
| `#` | Position in the table |
| `Name` | Column name |
| `Type` | Full data type, for example `varchar(255)` |
| `Null` | `YES` if the column accepts `NULL` |
| `Key` | `PRI` primary key, `UNI` unique, `MUL` first column of a non-unique index |
| `Extra` | `auto_increment`, generated columns, and the like |

- **Note:** character set, collation and comments are not shown here. They are in **DDL**.

{keys}

## DBA notes

- **Why it matters:** the type is what the optimizer and the storage engine work with: size, comparisons, index use.
- **Watch for:** `MUL` columns that join to other tables with a different type or collation: the index cannot be used.
- **Watch for:** a wide `varchar` in an index, or `utf8mb4` on every column when `ascii` would do.
- **Tip:** a column that is `NULL`-able but never null is a candidate for `NOT NULL`.
