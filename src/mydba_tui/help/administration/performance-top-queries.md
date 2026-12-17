---
summary: "Statements ranked by total time, as normalized digests."
order: 120
keywords: [top queries, slow queries, digest, statement_analysis, latency, explain, rows examined, tmp tables]
related: [administration/performance-full-scans, administration/performance, administration/performance-indexes]
parent: administration/performance
keys: administration:topqueries
---
# Top Queries

## What it is

The statements that cost the most time on the server, grouped by *digest* (the same statement with the values removed), with counts and latencies. It comes from `sys.statement_analysis`.

## Using this view

Source: `sys.statement_analysis`. One row per **statement digest**: the same statement with the literal values removed, so many calls count as one.

| Column group | Meaning |
|---|---|
| Executions | How many times it ran |
| Latency | Total, average and maximum time |
| Rows | Rows sent and examined |
| Temporary tables | In memory and on disk |
| Full scans | Runs that scanned without an index |

- **Do:** `Enter` opens the normalized statement and a captured **sample** with real values.
- **Do:** `T` sends the statement to the SQL Workspace to run `EXPLAIN`.
- **Tip:** `/` filters by statement text.
- **Note:** the statement is highlighted as SQL, shown on one line and cut to about 60 characters. `Enter` shows the full text.

{keys}

## DBA notes

- **Why it matters:** start tuning with the statement that costs the most **total** time, not the slowest single run.
- **Watch for:** rows examined far above rows sent: the statement reads much and returns little. Look for a missing index.
- **Watch for:** temporary tables on disk, and full scans.
- **Note:** digests come from `performance_schema.events_statements_summary_by_digest`. They start again after a restart or a reset of the summary tables.
- **Note:** the sample is one real statement of that digest, with its values.
