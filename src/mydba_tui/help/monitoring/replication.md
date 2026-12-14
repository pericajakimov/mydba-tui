---
summary: "Replica lag graph and the state of each replication channel."
order: 50
keywords: [replication, lag, replica, io thread, sql thread, seconds behind, channel]
related: [administration/replication, guides/read-replication-lag]
parent: monitoring/panel
keys: monitoring
---
# Monitoring: Replication

## What it is

The replication lag of a replica as a live graph, with the state of each channel's threads.

## Using this view

A live graph of replica lag, and for each channel the state of the IO and SQL threads and the seconds behind.

- **Note:** on a server that is not a replica, a short note replaces the graph.
- **Tip:** the full replication picture (positions, relay log, GTIDs) is in **Administration**.

{keys}

## DBA notes

- **Why it matters:** watch lag as it builds, for example during a big batch on the source.
- **Note:** replication is read in the same sample only on servers with replica channels. A standalone server, a primary or an Aurora writer or reader sends no replication statement.
- **Do:** see **Read replication lag** for how to find where the lag comes from.
