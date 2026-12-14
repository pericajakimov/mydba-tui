---
summary: "The SQL editor: run, format, autocomplete, files."
order: 10
keywords: [editor, autocomplete, format, undo, highlight, hints, version comments, open file, save]
related: [workspace/panel, workspace/results]
parent: workspace/panel
keys: workspace
---
# SQL editor

## What it is

The part of the Workspace where you write SQL. It highlights the code, completes names, formats statements, and keeps undo history.

## Using this view

A normal text editor for SQL, with highlighting and autocomplete.

| Key | Does |
|---|---|
| `F5` | Run the selection, or everything |
| `F3` | Format the selection, or everything |
| `Ctrl+O` | Open a SQL file into the editor |
| `Ctrl+S` | Save the editor text to a file |
| `Ctrl+G` | Copy the SQL (selection, or all) |
| `Ctrl+A` | Select all |
| `Ctrl+Z`, `Ctrl+Y` | Undo, redo |

- **Tip:** autocomplete opens after two characters. `Tab` or `Enter` accepts, `Up` and `Down` choose, `Esc` closes it.
- **Tip:** type `schema.` to complete the objects of that schema.
- **Note:** format and file load each undo in one step.
- **Note:** letter keys type in the editor, so copy is `Ctrl+G` here, not `G`.

{keys}

## DBA notes

- **Why it matters:** `/*!80000 ... */` version comments and `/*+ ... */` optimizer hints are code, not comments. They are coloured as code and the formatter keeps them.
- **Note:** `--` is a comment only when a space follows it, as in MySQL.
- **Note:** the formatter uses the MySQL dialect. A statement it cannot read is left as written, and a message says how many.
- **Tip:** set `format_rules` in `settings.yaml`: `keyword_case` (`upper`, `lower`, `preserve`), `indent_width`, `select_star_inline`.
- **Note:** every statement you run is written to `sql.log` as sent.
