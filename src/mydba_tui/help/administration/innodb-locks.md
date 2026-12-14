---
summary: "Row-lock waits: which session waits and which one blocks it."
order: 40
keywords: [locks, lock wait, blocking, blocker, row lock, gap lock, innodb_lock_waits, deadlock]
related: [administration/transactions, administration/metadata-locks, administration/innodb-status, guides/find-blocking-transaction]
parent: administration/panel
keys: administration:locks
---
# InnoDB Locks

## What it is

A list of row-lock waits: one row for each session that waits, and the session that blocks it. It answers "why is my statement waiting?". An empty list is the healthy state.

## Using this view

One row per waiting session and its blocker, longest wait first. **An empty list is healthy: nothing is blocked.**

| Column | Meaning |
|---|---|
| `Wait Age` | How long the waiter has waited |
| `Locked Table` | `schema.table` the lock is on |
| `Waiting PID`, `Waiting User` | The blocked session |
| `Waiting Mode` | Lock mode it asks for (`X`, `S`, `X,GAP`, ...) |
| `Waiting Query` | What it runs |
| `Blocking PID`, `Blocking User` | The session that holds the lock |
| `Blocking Mode` | Lock mode it holds |
| `Blocking Query` | What it runs; `(idle)` when it runs nothing now |

- **Do:** `Enter` opens both sessions in full, the lock modes explained, and the blocker's recent statements. An idle blocker has no current query, so its history shows how it got the lock.
- **Do:** `K` kills the **blocking** connection (asks first).
- **Note:** if the view says unavailable, the `sys` schema or a privilege is missing, or the server is MariaDB.

{keys}

## DBA notes

- **Why it matters:** this is the answer to "why is my statement waiting?". It ends with error 1205 after `innodb_lock_wait_timeout` (default 50 seconds).
- **Watch for:** a blocker with `(idle)` and a large age: an open transaction nobody finished.
- **Note:** source is `sys.innodb_lock_waits`, built on `performance_schema.data_lock_waits` in MySQL 8.0 and later.
- **Note:** gap locks (`GAP`) come from the `REPEATABLE READ` isolation level; `READ COMMITTED` uses far fewer.
- **Watch for:** killing a blocker rolls its work back, which can take as long as the work did.
