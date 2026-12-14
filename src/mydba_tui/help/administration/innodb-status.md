---
summary: "InnoDB health at a glance: purge lag, open transactions, last deadlock."
order: 60
keywords: [innodb, history list length, purge, deadlock, show engine innodb status, trx_rseg_history_len]
related: [administration/transactions, administration/innodb-locks, guides/read-innodb-deadlock]
parent: administration/panel
keys: administration:innodb
---
# InnoDB Status

## What it is

A short health summary of InnoDB, taken from `SHOW ENGINE INNODB STATUS` and related tables. It shows three things: purge lag (history list length), open transactions, and the latest deadlock.

## Using this view

A summary, not the whole `SHOW ENGINE INNODB STATUS` text. A coloured banner shows the worst condition.

| Part | Shows |
|---|---|
| **History List Length** | Purge lag, with a trend graph of up to 30 minutes |
| **Active Transactions** | Open transactions, how many are in `LOCK WAIT`, the oldest one |
| **Latest Deadlock** | When, how many transactions, which was rolled back, count since startup |

| Colour | History list length | Oldest transaction |
|---|---|---|
| warning | 100,000 or more | 60 seconds or more |
| error | 1,000,000 or more | 600 seconds or more |

- **Do:** `D` or `Enter` opens the full text of the latest deadlock, statements highlighted.
- **Note:** "No deadlock recorded" is the healthy state. A past deadlock does not colour the banner.
- **Note:** the thresholds are fixed.

{keys}

## DBA notes

- **Why it matters:** a growing history list means purge cannot keep up, usually because a long transaction keeps old row versions alive. See **Transactions**.
- **Note:** InnoDB keeps only the most recent deadlock. Set `innodb_print_all_deadlocks` to write every one to the error log.
- **Note:** without the `PROCESS` privilege the affected parts say so, and the banner says the view is limited.
- **Note:** `mydba` never changes server settings, so it does not enable InnoDB metric counters for you.
