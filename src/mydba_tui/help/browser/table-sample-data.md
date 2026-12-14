---
summary: "Look at the first or last five rows, only when you ask."
order: 80
keywords: [sample data, first rows, last rows, preview, select, primary key]
related: [browser/table-columns, workspace/panel]
parent: browser/panel
keys: browser
---
# Table: Sample Data

## What it is

A quick look at a few rows of the table. It reads data **only when you press a button**.

## Using this view

Nothing loads by itself. Press a button:

| Button | Runs |
|---|---|
| **First 5 rows** | `SELECT ... ORDER BY <primary key> ASC LIMIT 5` |
| **Last 5 rows** | `SELECT ... ORDER BY <primary key> DESC LIMIT 5` |

- **Note:** a table without a primary key is read with no `ORDER BY`.
- **Note:** rows are shown one value per line, with right-aligned column names, so wide tables fit.
- **Note:** long values are cut: binary over 16 bytes shows `<binary>`, short binary shows hex, text and JSON are cut at 100 characters.
- **Tip:** for real querying, use the SQL Workspace.

{keys}

## DBA notes

- **Why it matters:** a quick check that the data looks as expected, with only a few rows read.
- **Note:** the statement is sent from `mydba` and written to `sql.log`.
- **Watch for:** on a huge table the last rows by primary key are read through the index, so it is quick; with no primary key it is not a cheap read.
