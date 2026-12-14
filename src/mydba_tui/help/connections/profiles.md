---
summary: "Your saved connections, by group. Pick one and press Enter."
order: 10
keywords: [profiles, connect, connection profile, groups, add, edit, copy, delete, login]
related: [connections/profile-form, connections/groups, connections/credentials-prompt]
keys: profiles
---
# Connection Profiles

## What it is

**Connection Profiles** is where you choose which server to work on. A profile is a saved connection: host, port, user, security and so on. One profile is **one endpoint**, for example one Aurora writer, one reader, or one standalone server.

How it is organised:

- Profiles are listed under **groups**, each with a colour. The groups are yours (by default `DEV`, `QA`, `STAGE` and `PROD`).
- `Enter` connects. If the profile has no password, you are asked for it.
- `A`, `E`, `C` and `D` add, edit, copy and delete profiles. `G` edits the groups.

Where to start:

1. Press `A` to add a profile (or edit the starter profile).
2. Choose its group, so you can tell production at a glance.
3. Press `Enter` to connect. The Object Browser opens.

- **Note:** passwords are better not stored. Leave the field empty, and `mydba` asks you when you connect.

## Using this view

A list of profiles, grouped under coloured group headings. Each profile is **one** endpoint: for example an Aurora writer, a reader or a standalone server.

- **Do:** move with `Up` and `Down` (headings are skipped) and press `Enter` to connect.
- **Do:** `A` adds a profile, `E` edits, `C` copies, `D` deletes (asks first).
- **Do:** `G` opens the groups.
- **Note:** profiles without a group are listed last, under **Ungrouped**.
- **Tip:** you can also start with `mydba --profile NAME`.

{keys}

## DBA notes

- **Why it matters:** the group colour (`PROD` is red by default) is your reminder of where you are before you run anything.
- **Note:** user name and password come from the profile, then from `login_path`, then from the option file (`~/.my.cnf` or the profile's file). A missing part is asked for.
- **Note:** `mydba` opens three connections to the server once you connect.
- **Watch for:** a failed login (errors 1044, 1045, 1698) opens the prompt again so you can correct it.
