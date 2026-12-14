---
summary: Find the session that blocks others, and decide what to do.
order: 10
keywords: [blocking, blocker, lock wait, stuck, waiting, kill, idle in transaction, timeout]
related: [administration/innodb-locks, administration/transactions, administration/metadata-locks, administration/process-list, monitoring/locks]
---
# Find a blocking transaction

## What it is

A session waits and does not finish. Someone else holds a lock it needs. This guide shows how to find who, and what to do about it.

## Using this view

Steps, in the Administration module (`A`):

1. **Do:** open **InnoDB Locks**. Each row is a waiting session and the session that blocks it. The longest wait is first.
2. **Do:** note the `Blocking PID` and its `Blocking Query`. `(idle)` means the blocker is not running a statement right now.
3. **Do:** open **Transactions** and find that connection id. `Age` and `Rows Locked` show how long it has been open and how much it holds.
4. **Do:** press `Enter` on the row to read its statement history, to see what the transaction did.
5. **Do:** decide. Ask the owner to commit or roll back, or kill it with `K` on **Process List**, **Transactions** or **InnoDB Locks**.

- **Tip:** if nothing shows in **InnoDB Locks** but a statement is stuck, check **Metadata Locks**: a DDL statement waits for a metadata lock held by an open transaction.
- **Watch for:** `mydba` never kills its own UI and Monitoring sessions, and warns before it ends your SQL Workspace session.

## DBA notes

- **Why it matters:** the usual blocker is an application session that opened a transaction and went idle. It shows no running query, only an old `Age`.
- **Note:** a waiting session fails with error 1205 after `innodb_lock_wait_timeout` seconds (default 50).
- **Note:** `sys.innodb_lock_waits` (the source of **InnoDB Locks**) is built on `performance_schema.data_lock_waits` in MySQL 8.0 and later.
- **Watch for:** killing a blocker rolls its transaction back. A transaction that changed many rows can take a long time to undo, and the locks stay until it ends.
- **Do:** after the incident, find out why the transaction stayed open (missing commit, long application step, a client that crashed).
