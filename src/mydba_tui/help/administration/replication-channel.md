---
summary: "One replication channel: its lag graph, source, position, applier, workers, errors and filters."
order: 101
keywords: [channel, replica, lag, applier, worker, relay log, delay, filter, gtid retrieved, io thread, sql thread]
related: [administration/replication, guides/read-replication-lag]
parent: administration/replication
keys: administration:replication
---
# Replication Channel

## What it is

One sub tab for one replication channel of this replica, named `channel: <name>` (`channel: default` for the unnamed channel). It shows the lag of this channel as a graph and the state of the channel in blocks: where it reads from, how far it has read and applied, what the applier threads do, and what went wrong. The tab label has the colour of the channel in the General graph and legend.

## Using this view

The banner and the live status line stay above the sub tabs. A load adds a tab for a new channel and removes the tab of a channel that is gone. The active tab and the scroll position of each tab are kept.

### Graph

- One line, in the colour of the channel, 10 rows high, with its own scale. The y axis ends at **40 s** and grows in steps of 40 s (80 s, 120 s, ...). A flat line at the bottom means a lag of 0.
- The window is fixed: dot columns of the graph times the refresh interval, shown at the left as `-<window>` (for example `-8m 20s`), with `now` at the right. It changes only on a terminal resize or when `I` changes the interval.
- One load is one dot, placed by its time. Dots up to 1.5 intervals apart are joined; a longer pause (live updates off, `R` by hand) is a gap.
- A gap also means the lag was `NULL`: the channel was not replicating at that time.
- **Note:** the graph fills only while live updates are on (`L`), or when you press `R`.
- **Note:** a channel with no lag value yet shows "No lag value in the window." instead of a graph.

### Blocks

| Block | Shows |
|---|---|
| **Source** | IO and SQL thread state, lag with a trend arrow, source host and port, user, UUID, server id, connection state, SSL, compression, heartbeat, retry settings, `GTID only` |
| **Position** | Source log read and applied (`Source log`, `Applied`), `Unapplied` bytes, relay log and its size, auto-position |
| **Applier** | Applier and coordinator state, single-threaded or the number of workers, and a table of workers (at most 8 per channel, errors and busy ones first; what each applies or applied last, apply time, error) |
| **Delay** | Only when a delay is set: the configured delay and what remains |
| **Last transaction** | `Last applied` GTID and `Applied after commit`; `Last queued` only when it is not the applied one; `Queueing now` |
| **Errors** | IO, SQL, connection, coordinator and worker errors, with the time when the server gives it |
| **Filters** | Replication filter rules of this channel |
| **GTID retrieved** | The GTID set this channel has fetched |

- **Note:** blocks without a value are left out.
- **Tip:** `Applied after commit` is the time between the commit on the source and the end of the apply here, for the last applied transaction. It is the real delay of that transaction.

{keys}

The arrow keys, `Page Up`, `Page Down`, `Home` and `End` scroll this tab; `Tab` moves focus. `R`, `L`, `I`, `G` and `F` work here as in General.

## DBA notes

- **Why it matters:** the lag value is in whole seconds and says nothing about a transaction that is still being applied. Read it with `Unapplied` bytes and the workers table.
- **Watch for:** `Unapplied` growing while the SQL thread is `Yes`: the applier cannot keep up with what the IO thread fetched.
- **Watch for:** `NULL` lag with a thread that is not `Yes`: the channel is not replicating. The error text is in the **Errors** block.
- **Watch for:** a lag that stays near the configured delay: that is the delay, not a fault. Only lag beyond the delay plus 30 s is reported as lagging.
- **Do:** compare with the other channels in the General graph. A lag on one channel only points to its source or to its filters; a lag on all of them points to this replica.
- **Note:** `mydba` only reads. Start, stop, reset and skip are done in the SQL Workspace.
