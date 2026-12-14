---
summary: "The modules, how to jump between them, and how to go back."
order: 20
keywords: [navigation, modules, esc, back, footer, tabs, focus]
related: [getting-started/all-keys, getting-started/first-steps, browser/panel, administration/panel, monitoring/panel, workspace/panel, connections/profiles]
---
# Modules and navigation

## What it is

How the tool is laid out and how to move around. There are five modules, one letter key for each, and the same keys work in the same way on every screen. The footer at the bottom always shows the keys that work right now.

## Using this view

| Module | Key | Use it for |
|---|---|---|
| **Object Browser** | `B` | Schemas, objects, DDL, grants, dependencies |
| **Administration** | `A` | Sessions, transactions, locks, users, variables, replication, performance |
| **Monitoring** | `M` | Live graphs of server activity |
| **SQL Workspace** | `W` | Write and run SQL, explain, export |
| **Connections** | `C` | Connection profiles and groups |

- **Note:** the key of the module you are in does nothing. The same letter goes to the same module from every module.
- **Note:** the SQL Workspace types letters into its editor, so it has the same targets in its `F2` menu under **Go to**.
- **Tip:** work stays as you left it: editor text, results and a running statement survive a trip to another module.

### Moving inside a module

- `Esc` goes back. From any module it goes to the Object Browser in one step.
- Tabbed screens (Administration, Monitoring) start with focus on the tab bar. `Left` and `Right` switch tabs, `Tab` moves into the tab.
- `Enter` on a grid row opens its details. `Esc` closes them.
- `F4` switches focus between the tree and the content in the Object Browser.
- `F10` exits the app.

## DBA notes

- **Tip:** open the SQL Workspace from a row with `T` (Process List, Transactions): the query is copied there with its details as comments.
- **Note:** the status bar at the top shows which connection you are on. Check it before you run anything on a production server.
