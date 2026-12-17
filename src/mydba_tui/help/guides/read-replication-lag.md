---
summary: "Tell real replication lag from noise, and find where it builds."
order: 20
keywords: [replication lag, seconds behind, replica, unapplied, sql thread, io thread, relay log, gtid]
related: [administration/replication, administration/transactions]
---
# Read replication lag

## What it is

A replica is behind its source. This guide shows how to tell real lag from a short burst, and where the delay builds up.

## Using this view

1. **Do:** open **Administration**, then **Replication** (`A`).
2. **Do:** read the banner and **Facts to look at**. `LAGGING` means a running replica is 30 seconds or more behind (plus its configured delay, if it has one). `BROKEN` means a thread stopped: read its error first.
3. **Do:** press `L` so the graph fills, then look at it. A rising line is a replica that falls behind. A flat line at 0 is healthy. Spikes that fall back are a burst, not a problem.
4. **Do:** open the `channel: <name>` sub tab of the channel and compare the two threads:
   - **IO thread** fetches events from the source.
   - **SQL thread** (the appliers) runs them.
5. **Do:** read `Unapplied`. Growing bytes mean the SQL thread cannot keep up with what was already fetched.
6. **Do:** keep `L` on to watch the trend live.

- **Tip:** with several channels, compare each one in the General graph and table; the banner shows the worst. Where lines are equal only the first is visible, so read the legend values.
- **Watch for:** lag that shows no number: the replica does not report it (`NULL`), for example when a thread is stopped.

## DBA notes

- **Why it matters:** the usual causes are one long transaction on the source (it reaches the replica as one big event), single-threaded apply, a replica with slower disks, and large statements without a primary key on the replica.
- **Note:** check `replica_parallel_workers` (the applier thread count and the workers are in the channel sub tab) and `replica_preserve_commit_order`. Before MySQL 8.0.26 the names start with `slave_`.
- **Note:** `Seconds_Behind_Source` is the figure used. It can read 0 while the IO thread is behind, so also watch `Unapplied` and the GTID sets.
- **Do:** compare the **GTID retrieved** set of the channel with the server **Executed** set in General: a gap between them is work the SQL thread still has to do.
- **Watch for:** a heavy query on the replica competes with the applier. Check its **Process List**.
