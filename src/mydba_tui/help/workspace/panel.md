---
summary: "The SQL Workspace: editor on top, results below."
order: 1
keywords: [workspace, sql, run, execute, f5, session, full screen, row limit]
related: [workspace/editor, workspace/results, workspace/more-actions-menu, workspace/explain-menu, getting-started/clipboard-and-terminals, getting-started/connections-and-sessions]
keys: workspace
---
# SQL Workspace

## What it is

The **SQL Workspace** is where you write and run SQL. It works like a small SQL client inside the tool: an **editor** on top, the **results** below, and everything on the keyboard.

How it is organised:

- The **editor** has highlighting, autocomplete, a formatter and undo.
- The **results** panel keeps every result of your session, newest at the bottom.
- Function keys do the work (`F5` run, `F6` explain, `F2` more actions), so letters stay free for typing.

Where to start:

1. Type a statement and press `F5`.
2. Read the result below. Press `F4` to move to it.
3. Press `F6` to see how MySQL runs the statement.
4. Press `F2` to export the result, clear it, or change the row limit.

- **Note:** the Workspace has its **own connection**. Your transaction and session variables live there, apart from the tool's own queries.

## Using this view

The editor is on top, the results below. Every function key works from either part.

| Key | Does |
|---|---|
| `F5` | Run the selected text, or the whole editor when nothing is selected |
| `F6` | Explain menu |
| `F2` | More actions menu |
| `F4` | Move focus between the editor and the results |
| `F7`, `F8` | Editor full screen, results full screen (press again to restore) |
| `F9` | Cancel the running statement |

- **Note:** several statements run one after another. `;` and `\G` (vertical output) end a statement.
- **Note:** results stay and new ones are added below, so the Workspace is a history of your session. `F2` then `L` clears it.
- **Tip:** the status bar shows your session id, the same id as in the Process List, marked `▶`.
- **Tip:** you can leave while a statement runs. A message tells you when it is done, and it stays until `Ctrl+N`.

{keys}

## DBA notes

- **Why it matters:** the Workspace has its own connection, `mydba [sql workspace]`. Your transaction and session settings live there, and the tool's own queries never run inside it.
- **Watch for:** an open transaction stays open when you leave the screen. Run `COMMIT` or `ROLLBACK`.
- **Note:** `USE db` is followed without asking the server, so autocomplete knows your database.
- **Note:** editor text and results are not saved when you exit. Save the SQL with `Ctrl+S`.
