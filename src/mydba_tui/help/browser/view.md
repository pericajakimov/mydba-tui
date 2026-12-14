---
summary: "A view: definer, security, updatable, check option, columns, definition."
order: 90
keywords: [view, definer, sql security, updatable, check option, definition, columns]
related: [browser/dependencies, browser/ddl]
parent: browser/panel
keys: browser
---
# View

## What it is

The properties of a view (definer, security, updatable) and its definition. The Columns tab lists the columns the view returns.

## Using this view

| Field | Meaning |
|---|---|
| `Definer` | Account the view runs as (with `SQL SECURITY DEFINER`) |
| `Security` | `DEFINER` or `INVOKER` |
| `Updatable` | Whether `INSERT`, `UPDATE`, `DELETE` can go through the view |
| `Check Option` | `NONE`, `LOCAL` or `CASCADED` |
| `Charset`, `Collation` | Settings used when it was created |

Below the fields is the highlighted definition. The **Columns** tab lists the resolved columns and types.

{keys}

## DBA notes

- **Watch for:** `DEFINER` security with a definer who was dropped: the view fails for everyone.
- **Why it matters:** a view hides its cost. See **Dependencies** for the tables it reads.
- **Note:** views with `GROUP BY`, `DISTINCT`, aggregates or unions are not updatable.
