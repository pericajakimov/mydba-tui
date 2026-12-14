---
summary: "The F6 menu: EXPLAIN as tree, JSON or ANALYZE."
order: 40
keywords: [explain, explain analyze, explain json, plan, optimizer, f6, tree]
related: [workspace/editor, administration/performance-top-queries]
parent: workspace/panel
---
# Explain menu

## What it is

A small menu that shows how MySQL would run your statement: as a tree, as JSON, or as a measured run.

## Using this view

Opens with `F6`. It runs on the selected text, or on the whole editor.

| Letter | Runs |
|---|---|
| `T` | `EXPLAIN` (tree) |
| `J` | `EXPLAIN FORMAT=JSON` |
| `A` | `EXPLAIN ANALYZE` |

- **Tip:** `Enter` takes the highlighted entry, the tree. `Esc` closes.
- **Tip:** send a statement here from **Top Queries** or the **Process List** with `T`.

## DBA notes

- **Watch for:** `EXPLAIN ANALYZE` **runs the statement** to measure it. Do not use it on a statement that changes data or is very heavy on production.
- **Note:** plain `EXPLAIN` does not run the statement.
- **Tip:** compare estimated and actual rows in the `ANALYZE` output; a big gap points to stale statistics (`ANALYZE TABLE`).
- **Note:** `EXPLAIN ANALYZE` needs MySQL 8.0.18 or later.
