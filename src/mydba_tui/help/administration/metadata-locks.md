---
summary: "Metadata-lock waits: DDL stuck behind a session."
order: 50
keywords: [metadata lock, mdl, alter table, ddl, waiting for table metadata lock, lock_wait_timeout]
related: [administration/transactions, administration/innodb-locks, guides/find-blocking-transaction]
parent: administration/panel
keys: administration:locks
---
# Metadata Locks

## What it is

A list of metadata-lock waits: sessions that wait for a lock on a table's *definition*, usually a DDL statement stuck behind a transaction. An empty list is the healthy state.

## Using this view

One row per session waiting for a table's metadata lock and the session that blocks it. **An empty list is healthy.**

| Column | Meaning |
|---|---|
| `Wait Age` | How long the waiter has waited |
| `Object` | The table the lock is on |
| `Waiting PID`, `Waiting Account` | The blocked session |
| `Waiting Lock` | Lock type it asks for (`EXCLUSIVE`, `SHARED_READ`, ...) |
| `Waiting Query` | What it runs |
| `Blocking PID`, `Blocking Account` | The session holding the lock |
| `Blocking Lock` | The lock type it holds |

- **Do:** `Enter` opens both sessions with the lock types explained and the blocker's recent statements, because this view carries no blocking query.
- **Do:** `K` kills the **blocking** connection (asks first).

{keys}

## DBA notes

- **Why it matters:** this is the classic "Waiting for table metadata lock" case. An `ALTER TABLE` waits for a transaction that has touched the table.
- **Watch for:** a transaction that ran one `SELECT` and stayed open still holds a shared metadata lock on the table until it ends.
- **Watch for:** while the `ALTER` waits, every new statement on that table queues behind it, so a small blocker can stop the whole table.
- **Note:** `lock_wait_timeout` (default 31536000 seconds, one year) decides how long a metadata-lock wait lasts.
- **Note:** source is `sys.schema_table_lock_waits`. It needs the metadata-lock instrument of `performance_schema`.
