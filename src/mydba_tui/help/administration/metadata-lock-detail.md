---
summary: "One metadata-lock wait: waiter, blocker and the lock types."
order: 51
keywords: [metadata lock, mdl, detail, lock type, shared_read, exclusive, statement history]
related: [administration/metadata-locks]
parent: administration/metadata-locks
keys: dialog:detail
---
# Metadata lock wait details

## What it is

A window with both sides of one metadata-lock wait, the lock types explained, and the blocker's recent statements.

## Using this view

Opens with `Enter` on a Metadata Locks row. It shows the waiting and the blocking session, the lock types explained, and the blocker's recent statements.

| Field | Meaning |
|---|---|
| `Object` | The table the lock is on |
| `Wait age` | How long the waiter has waited |
| Each session | Connection id, account, lock type explained, query |
| **Blocking session statement history** | Recent statements of the blocker, newest first |

### Lock types

| Type | Taken by |
|---|---|
| `SHARED_READ` | `SELECT` |
| `SHARED_WRITE` | `INSERT`, `UPDATE`, `DELETE` |
| `SHARED_UPGRADABLE` | `ALTER TABLE` while it prepares |
| `EXCLUSIVE` | `ALTER TABLE` (final step), `DROP TABLE` |

{keys}

## DBA notes

- **Why it matters:** the metadata view has no blocking query, so the history is the way to see what the holder ran.
- **Watch for:** a holder whose last statement was a plain `SELECT` and is idle: the transaction is still open and holds `SHARED_READ`.
