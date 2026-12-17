---
summary: "Replication health, lag graph, channels, clients, binary logs, GTIDs and Galera state."
order: 100
keywords: [replication, replica, lag, channel, gtid, binlog, galera, pxc, io thread, sql thread, relay log, clients, graph]
related: [administration/panel, administration/replication-channel, guides/read-replication-lag]
parent: administration/panel
keys: administration:replication
---
# Replication

## What it is

The one place for replication in `mydba`: a health verdict over all channels, a lag graph with one line per channel, findings that name what is wrong, the clients that read this server's binary log, the binary logs, the GTID state and Galera state. It only reads.

How it is organised:
- A **banner** and a **live status line** stay on top.
- Under them are sub tabs: **General**, then one tab per replication channel named `channel: <name>` (`channel: default` for the unnamed channel). The label has the colour of the channel in the graph.
- Tabs follow the channels: a new channel gets a tab, a channel that is gone loses it.

Where to start:
1. Read the **banner**: `BROKEN`, `LAGGING`, `HEALTHY`, `GALERA`, `PRIMARY` or `STANDALONE`.
2. Read **Facts to look at**: each line names the channel, worker or `user@host`.
3. Open the tab of a channel for its graph, position, workers and errors (see **Replication Channel**).

What it does not do: start, stop, reset or skip anything. That is the SQL Workspace.

## Using this view

The General tab, top to bottom. A block shows only when it applies, so a standalone server shows "No replication configured on this server."

| Block | Shows |
|---|---|
| **Graph** | Lag of every channel, one line each, with a legend of the latest value per channel |
| **Facts to look at** | Findings: stopped threads, errors, lagging channels, backlog, relay log size, delayed channels, clients without encryption or compression |
| **Channels** | One row per channel: `IO`, `SQL`, `Lag` with a trend arrow, `Source`, `Delay`, `Workers` (`busy/total`), `Last error` |
| **Replication Clients** | Everything that reads this server's binary log |
| **Binary Logs** | Current binlog file and position, format, row image, row metadata, log count and size |
| **GTID** | Server `Executed` and `Purged` sets, one UUID per line, aligned |
| **Galera / PXC Cluster** | Galera or PXC only: cluster name, status, local state, nodes, flow control |

### Graph

- Braille lines, 10 rows high. Labels: `-<window>` at the left (for example `-8m 20s`) and `now` at the right.
- The window is fixed: dot columns of the graph times the refresh interval. It changes only when the terminal is resized or `I` changes the interval.
- Each load is one dot, placed by its time. Dots up to 1.5 intervals apart are joined. A longer pause (live updates off, `R` by hand, a lost connection) is a gap.
- `NULL` lag is a gap, not a line at 0: the channel was not replicating.
- The y axis ends at **40 s** and grows in steps of 40 s (80 s, 120 s, ...). A flat line at the bottom is a lag of 0.
- **Note:** when several channels have the same value at the same place, only the first line in legend order is visible. The legend has the exact values and each channel has its own graph in its tab.
- **Note:** the graph fills only while live updates are on (`L`), or when you press `R`. There is no background sampling.

### Findings and limits

| Finding | Limit |
|---|---|
| Lagging channel | `30 s` plus the channel's configured `SQL_Delay` |
| Backlog not applied | `512 MB` retrieved and not applied |
| Relay log size | `4 GB` |
| Lines per kind | `20`, then "N more not listed" |

- **Note:** a delayed channel is information, not a fault. Only lag beyond its delay counts as lagging.
- **Note:** the limits are fixed. A client is listed as without encryption or compression only when that is known, and never when it connects from the server itself.

### Replication Clients

Read from the `performance_schema` thread list: every thread with the command `Binlog Dump` or `Binlog Dump GTID`. These are replicas, CDC tools and `mysqlbinlog`.

| Column | Meaning |
|---|---|
| `Host`, `User` | Where the client connects from, and as which account (`socket` for a local socket) |
| `Streaming` | `GTID` or `position` |
| `Open for` | How long the connection has been open |
| `Encrypted` | TLS version (and cipher when there is room), `no`, or `?` when not known |
| `Compressed` | Algorithm (`zstd`, `zlib`), `yes`, `no`, or `?` |
| `Sent`, `Rate` | Bytes sent and the rate since the previous load (a dash on the first load) |
| `State` | Thread state of the dump thread |
| `MySQL replica` | Server id and UUID when the client is matched with a row of `SHOW REPLICAS`, else a dim `-` |

- **Note:** the match uses a host that is unique on both sides, or the one client and the one `SHOW REPLICAS` row that are left over. With two or more left over, none is marked, because a wrong mark is worse than none.
- **Watch for:** an empty list on a server that has replicas. The list needs an account that can see all threads. If it cannot, the list can look empty.

{keys}

- `Tab` moves focus. The arrow keys, `Page Up`, `Page Down`, `Home` and `End` scroll the pane in focus. Each sub tab scrolls on its own.
- `R`, `L`, `I`, `G` and `F` work from any sub tab. `G` and `F` copy and save the **whole** report: the verdict, General, then every channel.
- **Note:** loaded once when opened. `L` turns live updates on, `R` reloads.

## DBA notes

- **Why it matters:** lag means a read from the replica can be older than the source. Look at the trend and at the channel, not at one value.
- **Why it matters:** a client that reads the binary log without encryption sends every change in clear text. Compression saves bandwidth on a slow link.
- **Watch for:** `BROKEN`: a stopped thread or an error. The text is in **Facts to look at** and in the channel tab.
- **Watch for:** `Unapplied` bytes growing in a channel tab: the SQL thread cannot keep up with what the IO thread fetched.
- **Watch for:** one channel lagging while the others are flat: the cause is that channel's source or its workers. All of them lagging points to this replica.
- **Do:** compare the `Rate` of a client with the link it uses before you blame the replica.
- **Note:** `SHOW REPLICA STATUS` is used from MySQL 8.0.22, `SHOW SLAVE STATUS` before and on MariaDB (old column names are mapped). `SHOW BINARY LOG STATUS` is used from 8.2.0. Older servers and MariaDB are best effort.
- **Note:** a server can be several things at once, for example a PXC node that is also a replica. Each block shows when it applies.
- **Note:** a missing privilege or an unsupported feature gives empty data, not an error.
- **Do:** see **Read replication lag** for how to find where lag builds.
