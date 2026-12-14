---
summary: "All global status counters, with a filter."
order: 90
keywords: [status, counters, show global status, threads_running, uptime, slow queries]
related: [administration/variables]
parent: administration/panel
keys: administration:table
---
# Status

## What it is

The server's global status counters, as `SHOW GLOBAL STATUS` returns them, with a filter. These are the numbers the server counts about itself since it started.

## Using this view

Every counter from `SHOW GLOBAL STATUS`, sorted by name.

- **Do:** `/` filters by name or value; `Esc` clears it.
- **Do:** `Enter` opens the full name and value.
- **Note:** reloads each time you show the tab, because counters change. `R` reloads on demand.

{keys}

## DBA notes

- **Why it matters:** most counters count **since startup** (see `Uptime`). To get a rate, read twice and divide the difference by the seconds between.
- **Tip:** useful counters: `Threads_connected`, `Threads_running`, `Max_used_connections`, `Aborted_connects`, `Slow_queries`, `Created_tmp_disk_tables`.
- **Tip:** `Innodb_buffer_pool_reads` against `Innodb_buffer_pool_read_requests` shows how often a read missed the buffer pool.
- **Note:** the **Monitoring** module graphs the important counters for you.
