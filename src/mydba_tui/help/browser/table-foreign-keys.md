---
summary: "Foreign keys this table has, and those that point at it."
order: 50
keywords: [foreign keys, references, referenced by, constraint, on delete, on update, cascade]
related: [browser/dependencies, browser/ddl]
parent: browser/panel
keys: browser
---
# Table: Foreign Keys

## What it is

The foreign keys of the table in both directions: those it has, and those other tables have that point to it.

## Using this view

| Section | Meaning |
|---|---|
| **References** | Foreign keys defined on this table, pointing to other tables |
| **Referenced By** | Foreign keys on other tables that point to this one |

Each key shows an arrow line (`customer_id → customers(id)`), then the `CONSTRAINT`, `FOREIGN KEY`, `REFERENCES` and `ON DELETE` / `ON UPDATE` rules.

- **Note:** MySQL has no cross-schema foreign keys here, so schema names are left out.

{keys}

## DBA notes

- **Why it matters:** **Referenced By** tells you what a `DELETE` or `TRUNCATE` on this table touches.
- **Watch for:** `ON DELETE CASCADE` chains: one delete can remove rows in several tables.
- **Watch for:** a foreign-key column without an index: MySQL creates one for you, but a dropped one makes deletes on the parent slow.
- **Note:** `TRUNCATE` and some `ALTER` statements fail on a table that is referenced.
