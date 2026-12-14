---
summary: "Replication health, lag, channels, binary logs, GTIDs and Galera state."
order: 100
keywords: [replication, replica, lag, channel, gtid, binlog, galera, pxc, io thread, sql thread, relay log]
related: [administration/panel, guides/read-replication-lag]
parent: administration/panel
keys: administration:replication
---
# Replication

## What it is

A read-only picture of replication on this server: a health verdict, a lag graph, the state of each replication channel, the local binary logs, the GTID sets, and Galera cluster state when it applies.

## Using this view

Read-only. Each part shows only when it applies, so a plain standalone server shows just "standalone".

| Part | Shows |
|---|---|
| **Banner** | Overall verdict, worst state first: `BROKEN`, `LAGGING`, `HEALTHY`, `GALERA`, `PRIMARY`, `STANDALONE` |
| **Lag graph** | Recent replica lag, up to 30 minutes. A healthy replica is a flat line at 0 |
| **Replica** (per channel) | IO and SQL thread state, lag with a trend arrow, source host and port, read and applied positions, `Unapplied` bytes, relay log, applier threads, auto-position, errors |
| **Binary Logs** | This host's current binlog file and position, format, row image, log count and size |
| **Connected Replicas** | Replicas connected to this host: server id, host, port |
| **GTID** | Mode and the Retrieved, Executed and Purged sets |
| **Cluster** | Galera or PXC only: cluster name, status, local state, node count, flow-control pause |

- **Watch for:** a `BROKEN` banner: a stopped thread or an error. The error text is in the channel section.
- **Watch for:** a `LAGGING` banner: a running replica at 30 seconds of lag or more.
- **Note:** loaded once. `R` reloads; `L` starts live refresh, and the graph then samples on the interval.

{keys}

## DBA notes

- **Why it matters:** lag means a read from the replica can be older than the source. Check the trend, not one value.
- **Watch for:** `Unapplied` bytes growing: the SQL thread cannot keep up with what the IO thread fetched.
- **Note:** `mydba` only reads. Start, stop, reset and skip are done in the SQL Workspace.
- **Note:** statements follow the server version: `SHOW REPLICA STATUS` from MySQL 8.0.22, `SHOW SLAVE STATUS` before and on MariaDB; `SHOW BINARY LOG STATUS` from 8.2.0.
- **Note:** a server can be several things at once (a PXC node that is also a replica). Each section shows when it applies.
- **Watch for:** a missing privilege or an unsupported feature gives empty data, not an error.
