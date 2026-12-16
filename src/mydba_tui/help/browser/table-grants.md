---
summary: "Who can access the table, and at which grant level."
order: 70
keywords: [grants, privileges, access, global, schema, table, column, users]
related: [browser/schema, administration/users, browser/ddl]
parent: browser/panel
keys: browser
---
# Table: Grants

## What it is

Who is allowed to access the table, combining the privileges from all grant levels: global, schema, table and column.

## Using this view

A table of `User`, `Level` and `Privileges`. The effective privileges come from four levels, combined:

| Level | Source | Applies to |
|---|---|---|
| **GLOBAL** | `mysql.user` | Every table |
| **SCHEMA** | `mysql.db` | Every table in the schema |
| **TABLE** | `mysql.tables_priv` | This table |
| **COLUMN** | `mysql.columns_priv` | Some columns of this table |

- **Note:** the account is drawn as **user**`@`host (a host with `%`, any machine, is red), each level has its own colour, privileges have a space after every comma, and a long list wraps under the **Privileges** column. The schema page of the browser lists the same grants for a whole schema, including procedures and functions.
- **Note:** view-only privileges (`CREATE VIEW`, `SHOW VIEW`) are left out of the table view.

{keys}

## DBA notes

- **Why it matters:** answers "who can read or change this table?" without joining the grant tables.
- **Watch for:** a **GLOBAL** `ALL` or `SELECT` on an application account.
- **Note:** privileges from roles are not shown here. See **Users** for the account's `SHOW GRANTS`.
