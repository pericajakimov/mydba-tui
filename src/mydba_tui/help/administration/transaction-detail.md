---
summary: "One transaction in full, with the recent statements of its connection."
order: 31
keywords: [transaction, detail, statement history, idle in transaction, started, rows locked]
related: [administration/transactions, guides/find-blocking-transaction]
parent: administration/transactions
keys: dialog:detail
---
# Transaction details

## What it is

A window with everything about one transaction, and the recent statements of its connection, so you can see what an idle transaction did.

## Using this view

Opens with `Enter` on a Transactions row.

| Field | Meaning |
|---|---|
| `Trx ID`, `Connection Id` | Transaction and connection ids |
| `User`, `Host`, `DB`, `State` | Owner and state |
| `Started`, `Age` | When it began and how long it has been open |
| `Rows locked` | InnoDB's estimate; includes index and gap locks |
| **Current statement** | What it runs now. "None (idle in transaction)" when it runs nothing |
| **Statement history** | The connection's recent statements, newest first, with timings |

- **Note:** the history loads after the window opens; a line says so while it loads.
- **Tip:** `G` copies the details and every statement as runnable SQL with comments.

{keys}

## DBA notes

- **Why it matters:** an idle transaction has no current statement. The history shows what it did before it went idle, which tells you who to ask.
- **Note:** history comes from `performance_schema.events_statements_history`. "No recent statements" can also mean the consumer is off, or the history already rolled over.
- **Watch for:** a large `Rows locked` on an idle transaction: it holds many locks while doing nothing.
