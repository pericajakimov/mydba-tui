---
summary: "Add or edit a connection profile: host, group, login, SSL and SSH."
order: 30
keywords: [profile, form, host, port, user, password, ssl, ssh, tunnel, jumphost, init command, login path, option file, compress, timeout]
related: [connections/profiles, connections/credentials-prompt]
parent: connections/profiles
---
# Profile form

## What it is

The form to add or edit one connection profile.

## Using this view

| Field | Meaning |
|---|---|
| **Name** | Name in the list. One profile, one endpoint |
| **Host**, **Port** | Server address; the default port is 3306 |
| **Group** | One of your profile groups |
| **Username**, **Default Database** | Optional |

`Tab` moves between fields, `Enter` in a field saves the form, `Esc` closes it without saving. The sections below are collapsed until you open them:

| Section | Fields |
|---|---|
| **Advanced** | Password, connect timeout (default 10 seconds), compression, init command, login path, option file and group suffix |
| **SSL options** | Mode, CA certificate, client certificate and key |
| **SSH jumphost** | Host, port, user and key file of the jump host |

- **Note:** leave the password empty to be asked on connect. `mydba` prefers that.
- **Tip:** the init command is SQL that runs after connecting, for example `SET SESSION ...`.

## DBA notes

- **Watch for:** a stored password is only **obfuscated** in `profiles.yaml`, not encrypted. Avoid it on shared systems.
- **Tip:** `login_path` reads credentials from `.mylogin.cnf` (made by `mysql_config_editor`). An option file reads them from a `.my.cnf` style file.
- **Note:** SSL `VERIFY_CA` and `VERIFY_IDENTITY` check the server certificate. `PREFERRED` encrypts only when the server offers it.
- **Note:** with an SSH jumphost the connection goes through a tunnel. All three `mydba` connections use it.
