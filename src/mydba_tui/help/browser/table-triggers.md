---
summary: "Triggers on the table: event, timing, definer and body."
order: 60
keywords: [triggers, before, after, insert, update, delete, definer, body]
related: [browser/trigger, browser/dependencies]
parent: browser/panel
keys: browser
---
# Table: Triggers

## What it is

The triggers defined on the table, each with its event, timing, definer and code.

## Using this view

One block per trigger, separated by a line: name, event (`INSERT`, `UPDATE`, `DELETE`), timing (`BEFORE`, `AFTER`), definer, creation time, and the highlighted body.

- **Tip:** select the trigger itself in the tree for its own page.
- **Tip:** `G` copies all triggers as SQL with comment headers.

{keys}

## DBA notes

- **Why it matters:** triggers run inside the statement that fires them, so a slow trigger slows every write.
- **Watch for:** several triggers for one event and timing: they run in the order `Action Order` gives.
- **Watch for:** a definer that no longer exists: the trigger fails with an error on every write.
- **Note:** `mysqldump` and `INSERT ... ON DUPLICATE KEY UPDATE` also fire triggers.
