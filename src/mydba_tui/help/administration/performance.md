---
summary: "Performance tab: top queries and sys schema breakdowns."
order: 110
keywords: [performance, sys schema, performance_schema, top queries, slow, drill-down, breakdown]
related: [administration/performance-top-queries, administration/performance-indexes, administration/performance-waits]
parent: administration/panel
keys: administration:table
---
# Performance

## What it is

A set of diagnostic grids built on the `sys` schema, which packages `performance_schema` data into the questions a DBA asks during an incident: what is slow, who drives the load, where is the I/O, which indexes are wasted.

## Using this view

A tab with sub tabs. Each sub tab is a grid from a `sys` schema view. `Enter` on a row opens a drill-down with related breakdowns as tabs.

| Sub tab | Question it answers |
|---|---|
| **Top Queries** | Which statements cost the most time? |
| **Users** | Which accounts drive the load? |
| **Hosts** | Which client hosts drive the load? |
| **Waits** | Where does the server wait? |
| **I/O** | Which files get the most I/O? |
| **Tables** | Which tables are accessed most? |
| **Indexes** | Which indexes are never used? |
| **Full Scans** | Which statements scan without an index? |
| **Memory** | Where is memory allocated? |

- **Note:** a sub tab loads the first time you show it. `R` reloads; `L` starts live refresh.
- **Tip:** `/` filters the grid; `Esc` clears the filter.

{keys}

## DBA notes

- **Why it matters:** these views answer incident questions without writing queries. All of them only read.
- **Watch for:** they need the `sys` schema and `performance_schema`. MySQL 8.0 and later, Percona and Aurora have both on by default.
- **Note:** on MariaDB and MySQL 5.7 (best-effort) a missing view shows an "unavailable" row with the server's error, not an empty list.
- **Note:** numbers count since server start, or since the summary tables were last reset.
