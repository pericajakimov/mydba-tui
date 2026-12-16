---
summary: "The tree of schemas and objects, and the metadata of the selected one."
order: 1
keywords: [object browser, tree, schema, tables, views, procedures, functions, events, triggers, metadata, reload]
related: [browser/schema, browser/table-general, browser/dependencies, browser/ddl, getting-started/modules-and-navigation]
keys: browser
---
# Object Browser

## What it is

The **Object Browser** shows what is in the database: schemas, tables, views, procedures, functions, events and triggers. It is **metadata first**. Selecting a table tells you what the table *is* (columns, indexes, size, DDL, who can use it), not what data it holds. Data is shown only when you ask.

How it is organised:

- The **tree** on the left lists schemas, and in each schema the six object types with counts.
- The **tabs** on the right describe the selected object. The tabs depend on the object type. A table has the most: General, Columns, Indexes, Partitions, Foreign Keys, Triggers, Grants, Dependencies, DDL and Sample Data.
- Everything loads on demand, so a big server stays quick.

Where to start:

1. Expand a schema, then a category, and select an object.
2. Read **General** for size and engine, then **Columns** and **Indexes**.
3. Use **Dependencies** before you change or drop anything.
4. Use **DDL** to copy the exact `CREATE` statement.

- **Note:** the Object Browser is the **home base** of the tool. `Esc` from any module comes back here.

## Using this view

The tree is on the left, the metadata of the selected object on the right. It shows **metadata first**: no table data is read unless you ask.

| Tree level | Contains |
|---|---|
| **Schema** | Tables, Views, Procedures, Functions, Events, Triggers, each with a count. Select a schema to see its details page (size, collation, largest tables, grants) |
| **Object** | One table, view, routine, event or trigger |

- **Do:** `Enter` or `Space` opens a node. Select an object with `Enter` to see its tabs.
- **Do:** `F4` switches focus between the tree and the tabs. In the tabs, `Left` and `Right` change tab.
- **Note:** a schema loads when you first expand it. A node shows `Loading` until the read arrives.
- **Note:** leaving the browser and coming back keeps the tree, the expanded nodes and the selected object. The schema list is refreshed in the background.
- **Tip:** `R` reloads the tree, rebuilds the dependency graph and reads the schema details again. Use it after you create or drop objects in the SQL Workspace.

{keys}

## DBA notes

- **Why it matters:** answers "what is this object?" without writing `information_schema` queries.
- **Note:** a table takes about 10 statements to describe. Over a slow link that can take seconds; choosing another object stops the first read at its next statement.
- **Note:** the dependency graph and the schema details (all schemas at once) are read once per connection on a background connection, so the tree never waits for them.
- **Tip:** `G` copies the shown tab. SQL tabs copy as runnable SQL with a comment header.
