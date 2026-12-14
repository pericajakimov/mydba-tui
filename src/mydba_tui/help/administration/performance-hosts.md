---
summary: "Activity by client host."
order: 140
keywords: [hosts, client host, host_summary, load, statements, io]
related: [administration/performance-users, administration/connections]
parent: administration/performance
keys: administration:table
---
# Performance: Hosts

## What it is

Activity of each client host. It is the same as the Users view, grouped by host. It comes from `sys.host_summary`.

## Using this view

Source: `sys.host_summary`. The same totals as **Users**, grouped by client host.

- **Do:** `Enter` drills into that host's statement latency, statement types, stages and file I/O.

{keys}

## DBA notes

- **Why it matters:** finds the machine behind a load spike, also when many accounts share one application server.
- **Note:** the server's own background threads appear as the host `background`.
- **Tip:** the **Connections** tab shows how many connections each host holds right now.
