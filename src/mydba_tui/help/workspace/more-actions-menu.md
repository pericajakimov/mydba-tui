---
summary: "The F2 menu: export, copy, clear, row limit, session log, reconnect, go to."
order: 30
keywords: [menu, f2, export, direct export, clear, row limit, session log, reconnect, go to]
related: [workspace/results, workspace/panel]
parent: workspace/panel
---
# More actions menu

## What it is

A small menu with the less frequent Workspace actions: export, copy, clearing, the row limit, the session log, reconnecting, and a jump to other modules.

## Using this view

Opens with `F2`. Press the letter, or use `Up` and `Down` and `Enter`. `Esc` closes it.

| Letter | Action |
|---|---|
| `E` | Export the last result to a file (you choose the format) |
| `D` | Direct export: run a query and stream its output to a file |
| `Y` | Copy: the results, or the SQL when the editor had focus |
| `F` | Save the same text to a file |
| `L` | Clear the results |
| `R` | Cycle the row limit |
| `G` | Save the session log |
| `X` | Reconnect (a fresh session) |
| `B`, `A`, `M`, `C` | Go to the Object Browser, Administration, Monitoring, Connections |

- **Note:** the copy and save entries follow the part that had focus when you opened the menu.

## DBA notes

- **Watch for:** `X` gives a **new session**: an open transaction, session variables and temporary tables are lost. Editor text and the log stay. It is refused while a statement runs.
- **Note:** the session log is deleted on a clean exit unless you save it with `G`. It holds what you ran in this session.
- **Tip:** use **Direct export** for results too large for the screen: it streams to the file with a progress status.
