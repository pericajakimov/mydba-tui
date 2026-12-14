---
summary: "The drill-down window of a Performance row: breakdowns as tabs."
order: 201
keywords: [breakdown, drill-down, performance, statement latency, stages, file io, redundant indexes]
related: [administration/performance]
parent: administration/performance
keys: dialog:detail
---
# Performance drill-down

## What it is

A window that opens from a Performance row and breaks that row down into more detail, one breakdown to a tab.

## Using this view

Opens with `Enter` on a Performance row. Each breakdown is a tab; a tab loads the first time you show it. `Left` and `Right` switch tabs.

| From | Breakdowns |
|---|---|
| **Users**, **Hosts** | Statement latency, statement types, stages, file I/O by total and by type |
| **Waits** | The wait event by user and by host |
| **I/O** | I/O by wait type and by thread (server-wide, as context) |
| **Tables** | Index statistics, InnoDB buffer-pool footprint |
| **Indexes** | Redundant indexes, each with a `DROP INDEX` statement |
| **Memory** | Memory by user and by thread |

- **Tip:** `G` copies the shown tab as a text table; on **Indexes** it adds the `DROP INDEX` statements as SQL.

{keys}

## DBA notes

- **Why it matters:** the summary names the suspect; the breakdown shows what it does.
- **Watch for:** drop statements here are only text. Check the redundant index is not needed by a foreign key or a rare query.
- **Note:** an unavailable breakdown shows the server's error and a hint.
