---
summary: "Buffer pool, flushing, row reads, row-lock waits and purge lag."
order: 20
keywords: [innodb, buffer pool, hit rate, dirty pages, flushed, history list length, log waits, row lock waits]
related: [administration/innodb-status, monitoring/locks]
parent: monitoring/panel
keys: monitoring
---
# Monitoring: InnoDB

## What it is

The health of InnoDB over time: buffer pool hit rate, flushing, row reads, and row-lock waits, plus purge lag as a number.

## Using this view

| Graph | Meaning |
|---|---|
| **Buffer pool hit rate (%)** | Share of page reads served from memory |
| **Pages flushed/sec** | Dirty pages written to disk |
| **Rows read/sec** | Rows InnoDB read |
| **Row lock waits/sec** | Times a row lock had to wait |

The strip shows the buffer pool size, the dirty-page percentage, the history list length (purge lag) and log waits.

{keys}

## DBA notes

- **Why it matters:** the hit rate shows whether the working set fits in the buffer pool.
- **Watch for:** a hit rate that falls below about 99% under load: reads go to disk. Check `innodb_buffer_pool_size`.
- **Watch for:** a history list length that keeps growing: a long transaction blocks purge. See **Transactions**.
- **Watch for:** rising log waits: the redo log buffer or log files are too small for the write load.
- **Note:** the history list length needs the `trx_rseg_history_len` metric. It reads as a dash when it is off.
