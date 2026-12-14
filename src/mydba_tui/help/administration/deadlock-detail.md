---
summary: "The latest detected deadlock, statements highlighted."
order: 61
keywords: [deadlock, detail, victim, holds the lock, waiting for this lock, rollback]
related: [administration/innodb-status, guides/read-innodb-deadlock]
parent: administration/innodb-status
keys: dialog:detail
---
# Deadlock details

## What it is

The full report of the latest InnoDB deadlock, with the statements highlighted.

## Using this view

The full text of the latest detected deadlock from `SHOW ENGINE INNODB STATUS`, with the statements highlighted.

| Part | Meaning |
|---|---|
| `Detected`, `Transactions involved` | When, and how many |
| `*** (1) TRANSACTION:` | A transaction and its statement |
| `HOLDS THE LOCK(S):` | Locks it already has |
| `WAITING FOR THIS LOCK TO BE GRANTED:` | The lock it waits for |
| `WE ROLL BACK TRANSACTION (n)` | The victim |
| `Deadlocks since startup` | Shown when the server reports it |

- **Tip:** `G` copies the text with its SQL as runnable statements. `T` on the InnoDB Status tab sends them to the SQL Workspace.

{keys}

## DBA notes

- **Why it matters:** read it as a cycle: each transaction waits for what the other holds.
- **Note:** if the text layout is not recognised, the raw section is shown instead.
- **Watch for:** large output can be cut by InnoDB, which can cut off the deadlock section.
