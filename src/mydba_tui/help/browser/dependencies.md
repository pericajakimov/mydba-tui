---
summary: "Objects that use the selected object, found by parsing SQL."
order: 130
keywords: [dependencies, references, used by, impact, graph, views, procedures, triggers, foreign keys]
related: [browser/table-foreign-keys, browser/panel]
parent: browser/panel
keys: browser
---
# Dependencies

## What it is

A list of the objects that use the selected object (views, routines, triggers, events and foreign keys). It tells you what could break if you change or drop it.

## Using this view

Every object that references the selected one, grouped by type with a count: `VIEW`, `PROCEDURE`, `FUNCTION`, `TRIGGER`, `EVENT`, `TABLE`. Each name is `schema.name`.

- **Note:** found by parsing the SQL of views, routines, triggers and events, and by reading foreign keys.
- **Note:** the graph is built once per connection in the background. The tab says so while it builds.
- **Do:** `R` rebuilds it, and reloads the tree. If a build failed, the tab shows the error and `R` builds again.

{keys}

## DBA notes

- **Why it matters:** check it before you drop, rename or change a table or column: it is the list of what could break.
- **Watch for:** SQL built as a string inside a routine is not seen by the parser.
- **Note:** objects created after the graph was built appear after `R`.
- **Note:** application code outside the database is not covered.
