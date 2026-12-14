---
summary: "Name, colour and order of your profile groups."
order: 20
keywords: [groups, profile groups, colour, order, prod, dev, qa, stage, rename]
related: [connections/profiles]
parent: connections/profiles
keys: groups
---
# Profile groups

## What it is

The groups that organise your connection profiles. A group has a name, a colour and a place in the list.

## Using this view

A group has a **name**, a **colour** and a place in the order. The default groups are `DEV`, `QA`, `STAGE` and `PROD`.

- **Do:** `A` adds, `E` edits, `D` deletes (asks first), `Shift+Up` and `Shift+Down` move the group.
- **Note:** renaming a group renames it in every profile that uses it.
- **Note:** the colour is a colour name or a hex value such as `#ff8c00`.
- **Note:** groups and profiles are saved in `profiles.yaml`.

{keys}

## DBA notes

- **Why it matters:** on a shared tooling server every endpoint is production. Group by cluster, role or application instead, and give the riskiest group a loud colour.
- **Tip:** put read-only reader endpoints in their own group, away from writers.
