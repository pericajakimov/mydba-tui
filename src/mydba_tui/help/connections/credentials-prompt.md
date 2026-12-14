---
summary: "Asked for a user name or password that the profile does not have."
order: 40
keywords: [login, credentials, password prompt, username, access denied, 1045]
related: [connections/profiles, connections/profile-form]
parent: connections/profiles
---
# Login prompt

## What it is

A small window that asks for the user name and password of a profile, when the profile does not have them or a login failed.

## Using this view

Shown when a profile has no user name or password, or when a login fails (errors 1044, 1045, 1698).

- **Do:** fill in the user name and password and press `Enter`. `Esc` cancels.
- **Note:** fields are filled in with what the profile has; you can change them for this connection.

## DBA notes

- **Why it matters:** a password you type is kept only in memory, in obfuscated form, so the UI and Monitoring connections can reconnect. It is never written to disk.
- **Note:** error 1045 is a wrong user or password. Error 1044 is a missing privilege on the database. Error 1698 is an account that uses a different authentication method (common for `root` on some Linux packages).
