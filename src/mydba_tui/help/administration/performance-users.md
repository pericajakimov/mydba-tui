---
summary: "Activity by account: connections, statements, latency, I/O."
order: 130
keywords: [users, accounts, user_summary, load, statements, io]
related: [administration/performance-hosts, administration/performance]
parent: administration/performance
keys: administration:table
---
# Performance: Users

## What it is

Activity of each account: statements, latency, connections and I/O. It comes from `sys.user_summary`.

## Using this view

Source: `sys.user_summary`. One row per account with its totals.

- **Do:** `Enter` drills into that account's statement latency, statement types, stages and file I/O.
- **Tip:** the busiest accounts come first.

{keys}

## DBA notes

- **Why it matters:** answers "who is hammering the server?" when the Process List shows only a moment.
- **Note:** the server's own background threads appear as the account `background`.
- **Tip:** compare with **Hosts** to tell an application from one noisy machine.
