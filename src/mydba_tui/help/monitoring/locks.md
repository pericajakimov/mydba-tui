---
summary: "Lock waits and blocked sessions, live."
order: 40
keywords: [locks, row lock waits, lock wait time, table locks, blocked sessions, contention]
related: [administration/innodb-locks, administration/metadata-locks, guides/find-blocking-transaction]
parent: monitoring/panel
keys: monitoring
---
# Monitoring: Locks

## What it is

The pulse of lock contention: how often and how long sessions wait for locks, and how many are blocked now.

## Using this view

| Graph | Meaning |
|---|---|
| **Row lock waits/sec** | How often a row lock waited |
| **Average row lock wait time** | How long those waits took |
| **Table locks waited/sec** | Table-level lock waits |
| **Current row lock waits** | Waits happening now |

The strip shows the number of blocked sessions and the longest current wait.

- **Do:** this tab shows **how much**. For **who**, go to **Administration** and **InnoDB Locks**.

{keys}

## DBA notes

- **Why it matters:** a rising line is contention building up before users complain.
- **Note:** the blocked-session figures need the `sys` schema. On MariaDB they show a dash.
- **Tip:** follow the steps in **Find a blocking transaction** when the current waits stay above 0.
