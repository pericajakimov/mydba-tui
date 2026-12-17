---
summary: "The Administration module: one tab per operational view."
order: 1
keywords: [admin, tabs, operations, live, refresh]
related: [administration/process-list, administration/transactions, administration/innodb-locks, administration/performance, administration/replication, monitoring/panel]
keys: administration
---
# Administration

## What it is

**Administration** is where you see what the server is doing and who is doing it. It answers the questions of a normal DBA day: who is connected, what is running, what is stuck, who is blocking whom, and is replication healthy.

It is **read-only**. It never changes a setting. The one action it offers is to end a session (`KILL`), and that always asks first.

How it is organised:

- One **tab** for each question: sessions, connections, transactions, locks, InnoDB health, accounts, variables, counters, replication and performance.
- Each tab loads **once** when you open it, so it does not load the server. Press `R` to reload, or `L` for live refresh.
- `Enter` on a row opens its **details**, with the full query and more context.

Where to start:

1. **Process List**: what is running right now.
2. **Transactions** and **InnoDB Locks**: when something is slow or stuck.
3. **Performance**: when the question is "what is slow in general".

- **Note:** the data comes over `mydba`'s own background connection. Your SQL Workspace session is never used for it.

## Using this view

Tabs along the top, one view each. The data of a tab loads when you open it.

| Tab | Shows |
|---|---|
| **Process List** | Sessions and what they run |
| **Connections** | Connection counts by user and host |
| **Transactions** | Open InnoDB transactions |
| **InnoDB Locks** | Row-lock waits: who waits for whom |
| **Metadata Locks** | Metadata-lock waits (DDL stuck behind a session) |
| **InnoDB Status** | Summary of `SHOW ENGINE INNODB STATUS` and the last deadlock |
| **Users** | Accounts and their grants |
| **Variables**, **Status** | Server variables and status counters |
| **Replication** | Channels, lag graph, clients of the binary log, GTIDs |
| **Performance** | Top queries and `sys` schema breakdowns |

- **Note:** focus starts on the tab bar. `Left` and `Right` switch tabs; `Tab` moves into the tab.
- **Tip:** `F1` on the tab bar shows this page; `F1` inside a tab shows that tab's help.
- **Tip:** a tab loads once when you open it. `R` reloads it, `L` starts live refresh, `I` sets the interval.

{keys}

## DBA notes

- **Why it matters:** everything here reads the server your profile points at, over `mydba`'s own connections, not your SQL Workspace session.
- **Watch for:** `mydba`'s own sessions are marked in the session lists (`▶` your Workspace, `◆` UI and Monitoring).
- **Tip:** start with **Process List**, then **Transactions** and **InnoDB Locks** when something is slow or stuck.
