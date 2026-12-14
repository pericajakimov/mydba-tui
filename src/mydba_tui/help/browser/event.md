---
summary: "A scheduled event: type, status, schedule, definer and body."
order: 120
keywords: [event, scheduler, schedule, every, one time, status, enabled, disabled, on completion]
related: [browser/dependencies, browser/ddl]
parent: browser/panel
keys: browser
---
# Event

## What it is

The properties of a scheduled event: its schedule, its status, and its code.

## Using this view

| Field | Meaning |
|---|---|
| `Type` | `ONE TIME` or `RECURRING` |
| `Status` | `ENABLED`, `DISABLED` or `SLAVESIDE_DISABLED` |
| `Execute At` / `Schedule` | When it runs: a time, or `EVERY n unit` |
| `Starts`, `Ends` | Limits of a recurring event |
| `On Completion` | `PRESERVE` or `NOT PRESERVE` (drop after the last run) |
| `Definer`, `Created`, `Modified` | Owner and timestamps |

The body is shown below, highlighted.

{keys}

## DBA notes

- **Watch for:** events only run when `event_scheduler` is `ON`. It is `ON` by default in MySQL 8.0 and later.
- **Note:** on a replica an event shows `SLAVESIDE_DISABLED`: it runs on the source, not the replica.
- **Watch for:** an event that fails does so silently; check the error log.
