---
summary: "Accounts sorted into groups, with their grants on demand."
order: 70
keywords: [users, accounts, grants, privileges, mysql.user, auth plugin, locked, password expired]
related: [administration/panel]
parent: administration/panel
keys: administration:table
---
# Users

## What it is

A list of the MySQL accounts, sorted into groups by what they are allowed to do (admin, application, monitoring, read-only and so on). Select one to see its grants.

## Using this view

One row per account, ordered by group, user and host. The group name is coloured.

| Column | Meaning |
|---|---|
| `Group` | Class of account, by rules (below) |
| `User`, `Host` | The account |
| `Locked` | Account is locked |
| `Password Expired` | Password has expired |
| `Password Changed` | When the password last changed |
| `Auth Plugin` | Authentication plugin |

- **Do:** `Enter` opens the account summary and its `GRANT` statements. They are read when you ask.
- **Note:** loaded once. `R` reloads; there is no live refresh.

### Groups (first match wins)

**System**, **Admin** (global `SUPER`, or `CREATE`+`ALTER`+`DROP`), **Personal** (a dot in the user name), **Application** (`CREATE`+`ALTER`+`DROP` on a schema), **Monitoring** (global `PROCESS`), **Replication**, **Read-Only**, **Special Purpose**.

{keys}

## DBA notes

- **Tip:** the rules are in the SQL file `sql/admin/users.sql`; edit it to change groups or colours.
- **Watch for:** accounts with host `%`, an old `Password Changed`, or an Admin group you did not expect.
- **Note:** `mysql_native_password` is deprecated since MySQL 8.0.34. New accounts use `caching_sha2_password`.
- **Tip:** `G` copies the grants as runnable SQL.
