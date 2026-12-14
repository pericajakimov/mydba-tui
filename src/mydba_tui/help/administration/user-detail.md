---
summary: "One account: its summary and its GRANT statements."
order: 71
keywords: [user, account, grants, show grants, privileges, detail]
related: [administration/users]
parent: administration/users
keys: dialog:detail
---
# User details

## What it is

A window with one account: its properties and its `GRANT` statements.

## Using this view

Opens with `Enter` on a Users row.

| Field | Meaning |
|---|---|
| `Group`, `User`, `Host` | Class of account and the account |
| `Locked`, `Password expired` | `yes` or `no` |
| `Password last changed` | When |
| `Auth plugin` | Authentication plugin |
| **Grants** | The `SHOW GRANTS` output, one statement per line |

- **Note:** grants are read when the window opens; a line says so while it loads.
- **Tip:** `G` copies the summary as comments and the grants as SQL ending with `;`.

{keys}

## DBA notes

- **Why it matters:** `SHOW GRANTS` shows what the account may do now, including privileges from roles.
- **Watch for:** `GRANT ALL`, `WITH GRANT OPTION`, and grants on `*.*` for an application account.
