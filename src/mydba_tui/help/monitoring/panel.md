---
summary: "A live dashboard of the connected server, one sub tab per theme."
order: 1
keywords: [monitoring, dashboard, graphs, live, sampling, refresh, sub tabs]
related: [monitoring/overview, monitoring/innodb, monitoring/throughput, monitoring/locks, administration/replication]
keys: monitoring
---
# Monitoring

## What it is

**Monitoring** is a live dashboard of the connected server. It answers one question: *is the server busy right now, and with what?* It is meant for a DBA who is connected over ssh and wants a quick picture, not for history or alerting. Use PMM, Grafana or CloudWatch for those.

How it is organised:

- **Sub tabs** by theme: Overview, InnoDB, Throughput and Locks.
- Each has four **graphs** of the last 30 minutes and a strip of **current numbers** below.
- It samples by itself, every few seconds, in the background. You do not have to press anything.

Where to start:

1. **Overview**: queries per second, threads, connections. Is the load normal?
2. If not, pick the sub tab that fits: **InnoDB** for memory and disk, **Locks** for waiting, **Throughput** for traffic.
3. For the cause, go to **Administration** (the Process List).

- **Note:** the history exists only while `mydba` runs. It starts empty when you start the tool.

## Using this view

Sub tabs along the top; each has four live graphs and a strip of numbers below. `Left` and `Right` switch tabs.

| Sub tab | Shows |
|---|---|
| **Overview** | Queries, threads, rows read and written, connections, uptime |
| **InnoDB** | Buffer pool, flushing, row reads, row-lock waits, purge lag |
| **Throughput** | Reads against writes, network traffic, slow queries, aborted connects |
| **Locks** | Lock waits and blocked sessions |

- **Note:** replication has one place, the **Replication** tab of **Administration**.
- **Note:** each graph shows the last **30 minutes**. The newest sample is at the right edge, with the current and peak values.
- **Note:** live updates are **on** by default, every 5 seconds. `L` pauses and resumes, `I` changes the interval (5, 10, 30, 60), `R` takes one sample now.
- **Tip:** sampling continues in the background when you leave Monitoring, so graphs are full when you return.
- **Note:** history is kept only for this run. It is not stored.

{keys}

## DBA notes

- **Why it matters:** a quick answer to "is the server busy right now, and with what?" over ssh. It does not replace PMM or Grafana for history.
- **Note:** each sample is two statements on a separate connection, `mydba [monitoring]`, with short limits, so it adds little load.
- **Note:** rates are the difference of a counter between two samples divided by the seconds between. A counter that goes backwards (a restart) counts as zero, not as a spike.
- **Watch for:** a gap in the graph: the connection was down or you used a server with no background connection.
