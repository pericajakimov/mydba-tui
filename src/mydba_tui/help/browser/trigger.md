---
summary: "A trigger: event, timing, table, order, definer and body."
order: 110
keywords: [trigger, event, timing, before, after, action order, definer, body]
related: [browser/table-triggers, browser/dependencies]
parent: browser/panel
keys: browser
---
# Trigger

## What it is

The properties of one trigger and its code.

## Using this view

| Field | Meaning |
|---|---|
| `Event` | `INSERT`, `UPDATE` or `DELETE` |
| `Timing` | `BEFORE` or `AFTER` |
| `Table` | The table it is on |
| `Action Order` | Position among triggers with the same event and timing |
| `Definer` | Account it runs as |
| `Created` | Creation time |

The body is shown below, highlighted.

{keys}

## DBA notes

- **Why it matters:** the trigger runs inside every matching write. Keep the body short.
- **Watch for:** a `BEFORE` trigger that changes `NEW` values: the stored value is not what the client sent.
- **Note:** triggers do not fire for cascaded foreign key actions.
