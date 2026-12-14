---
summary: "One session in full: every field and the whole query."
order: 11
keywords: [session, detail, query, kill, connection id]
related: [administration/process-list]
parent: administration/process-list
keys: dialog:detail
---
# Session details

## What it is

A window with everything about one session, untruncated: all its fields and its whole query.

## Using this view

Opens with `Enter` on a Process List row. It shows every field untruncated and the highlighted query.

| Field | Meaning |
|---|---|
| `Connection Id` | The id `KILL` takes |
| `Session` | Says when it is one of `mydba`'s own sessions |
| `User`, `Host`, `DB` | Account, client host, default database |
| `Command`, `Time`, `State` | What it does, for how long, in which state; `Time` in seconds and as days, hours, minutes |
| `Program` | Client program name |

- **Tip:** `G` copies the details as `-- ` comments followed by the full query, ready to paste into the SQL Workspace.
- **Tip:** `F` saves the same text to a file. `Esc` closes.

{keys}

## DBA notes

- **Why it matters:** the grid cuts the query at 80 characters; here you see all of it.
- **Do:** paste it into the SQL Workspace and run `EXPLAIN`, or compare it with **Top Queries**.
