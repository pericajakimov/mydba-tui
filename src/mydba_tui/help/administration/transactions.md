---
summary: "Open InnoDB transactions, longest running first."
order: 30
keywords: [transactions, trx, innodb_trx, idle in transaction, rows locked, long running, rollback]
related: [administration/innodb-locks, administration/innodb-status, guides/find-blocking-transaction]
parent: administration/panel
keys: administration:transactions
---
# Transactions

## What it is

A list of the open InnoDB transactions, the oldest first. For each one it shows who owns it, how long it has been open, how many rows it has locked, and the statement it runs now.

## Using this view

One row per open InnoDB transaction. The oldest is first, so stuck ones surface at the top.

| Column | Meaning |
|---|---|
| icon | Marks `mydba`'s own sessions (see Connections and sessions) |
| `Trx ID` | InnoDB transaction id |
| `Conn ID` | Connection id; the same number as in the Process List |
| `User`, `Host`, `DB` | Who owns it and where it runs |
| `State` | `RUNNING`, `LOCK WAIT` and the like |
| `Age` | How long the transaction has been open |
| `Rows Locked` | InnoDB's estimate; includes index and gap locks, so it can exceed the table size |
| `Query` | The statement it is running now; empty when it is idle |

- **Do:** `Enter` opens the full details and the recent **statement history** of the connection, newest first.
- **Tip:** `T` sends the query to the SQL Workspace; `K` kills the connection (asks first).

{keys}

## DBA notes

- **Why it matters:** an open transaction holds its locks, and keeps undo records alive, until it commits or rolls back.
- **Watch for:** a high `Age` with an empty `Query`: the application opened a transaction and went idle. This is the usual blocker.
- **Watch for:** `State` = `LOCK WAIT`. Open **InnoDB Locks** to see what it waits for.
- **Note:** data comes from `information_schema.innodb_trx` joined to the process list. It needs the `PROCESS` privilege.
- **Note:** the statement history comes from `performance_schema.events_statements_history`. If that consumer is off, you see "No recent statements".
- **Why it matters:** long transactions make the history list grow, which slows purge. See **InnoDB Status**.
