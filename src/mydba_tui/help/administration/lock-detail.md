---
summary: "One InnoDB lock wait: waiter, blocker and what each holds."
order: 41
keywords: [lock wait, detail, lock mode, gap, record, blocker, statement history]
related: [administration/innodb-locks, guides/find-blocking-transaction]
parent: administration/innodb-locks
keys: dialog:detail
---
# Lock wait details

## What it is

A window with both sides of one row-lock wait: the waiting and the blocking session, with their queries, the lock modes explained, and the blocker's recent statements.

## Using this view

Opens with `Enter` on an InnoDB Locks row. It shows the **waiting** and the **blocking** session in full, with their queries highlighted.

| Field | Meaning |
|---|---|
| `Locked table`, `Lock type` | Where the lock is, and whether it is a record or a table lock |
| `Wait age` | How long the waiter has waited |
| Each session | Connection id, account, lock mode explained, query |
| **Blocking session statement history** | Recent statements of the blocker, newest first |

### Lock modes

| Mode | Meaning |
|---|---|
| `S`, `X` | Shared, exclusive |
| `IS`, `IX` | Intention shared, intention exclusive (table level) |
| `GAP` | Locks the gap before a record |
| `REC_NOT_GAP` | The record only, no gap |
| `INSERT_INTENTION` | An insert waits for a gap lock |

{keys}

## DBA notes

- **Why it matters:** an idle blocker has no current query. Its history shows which statement took the lock.
- **Watch for:** `GAP` modes: the blocker locks a range, not a row. Common under `REPEATABLE READ`.
- **Do:** close this window and press `K` on the row to kill the blocker, if the owner cannot finish it.
