---
summary: "The CREATE statement of the object, highlighted."
order: 140
keywords: [ddl, show create table, create statement, definition, partitions, version comment]
related: [browser/table-columns, browser/table-partitions]
parent: browser/panel
keys: browser
---
# DDL

## What it is

The `CREATE` statement of the selected object, as `SHOW CREATE` returns it, highlighted.

## Using this view

The output of `SHOW CREATE` for the selected object, highlighted and laid out like a `mysqldump` file.

- **Note:** parts the server wraps in version comments, such as `/*!50100 PARTITION BY ... */`, are shown as **code**, not as comments. They run on servers of that version or newer.
- **Note:** optimizer hints (`/*+ ... */`) are shown as code too.
- **Tip:** `G` copies the DDL as runnable SQL with a comment header. `F` saves it to a file.

{keys}

## DBA notes

- **Why it matters:** this is the full truth about a table: character set, collation, comments, generated columns, partitions.
- **Tip:** paste it into the SQL Workspace to create the same table on another server.
- **Note:** `DEFINER` clauses move with the DDL. A definer that does not exist on the target server needs a change.
