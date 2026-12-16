# Security

## Purpose

`mydba` is an interactive database administration tool intended for experienced MySQL DBAs.

The goal of the security model is to minimize credential exposure while remaining compatible with existing MySQL tooling and operational workflows.

Security should never come at the expense of usability, but convenience must never compromise production environments.

---

# Design Principles

The security model follows these principles:

- Secure by default.
- Least privilege.
- Explicit user actions.
- Transparency.
- Compatibility with existing MySQL tools.
- No hidden credentials.
- No hidden SQL.

---

# Threat Model

The primary deployment scenarios are:

- Shared Linux tooling servers
- Individual DBA workstations

These environments have different security requirements and are treated differently.

---

# Shared Tooling Servers

A shared tooling server is the primary production deployment model.

Typical characteristics:

- Shared EC2 instance
- Shared Linux account (commonly `root`)
- Multiple DBAs
- Multiple DevOps engineers
- Multiple BI users

Connection profiles are shared.

Database credentials are **not**.

---

# Local Workstations

A local workstation is typically used by a single DBA.

Convenience features are acceptable provided they remain optional.

Examples include:

- Stored passwords
- Encrypted local password storage

These features should never be enabled automatically.

---

# Connection Profiles

A connection profile represents a single database endpoint.

Profiles may contain:

- Connection name
- Environment
- Hostname
- Port
- Username (optional)
- Default database (optional)
- SSL settings (optional)
- SSH tunnel settings (optional)

Passwords are optional and should not be stored by default.

---

# Password Policy

The preferred workflow is:

Store:

- Connection information
- Username

Prompt for:

- Password

Every connection.

This minimizes the impact of compromised profile files.

---

# Stored Passwords

Password storage is supported only as a convenience feature.

Typical use cases include:

- Local laptop
- Dedicated monitoring accounts
- Read-only operational accounts

Stored passwords are obfuscated (XOR + base64 with a machine-derived key)
to prevent plaintext exposure in configuration files. This is not
cryptographic security but prevents casual reading.

Stored passwords should never be required for normal operation.

---

# Existing MySQL Credentials

`mydba` should integrate with existing MySQL credential mechanisms whenever possible.

Supported sources include:

- `.mylogin.cnf` (via `login_path` in profile)
- `.my.cnf` (via `option_file` and `option_group` in profile)

This allows users to reuse credentials already managed by standard MySQL tools.

Priority when connecting:

1. Explicit profile fields always win.
2. Login path credentials from `.mylogin.cnf`.
3. Option file/group values from `.my.cnf`.

---

# SSL Support

SSL behavior is controlled by the `ssl_mode` setting in each profile.

Supported modes:

- DISABLED — No SSL connection
- PREFERRED — Use SSL if the server supports it (default)
- REQUIRED — Require SSL, do not verify certificate
- VERIFY_CA — Require SSL and verify server CA certificate
- VERIFY_IDENTITY — Require SSL, verify CA, and verify server hostname

When a CA certificate, client certificate, or client key is provided, they are passed to the MySQL driver.

SSL validation errors are reported exactly as returned by the driver.

---

# SSH Tunnels

Profiles may optionally define SSH tunnel parameters.

If configured:

- Establish the SSH tunnel to the jump host first.
- Forward a local port to the remote MySQL server.
- Connect MySQL through the forwarded port.
- Report connection failures without modification.

Supported SSH authentication:

- Key-based authentication (RSA keys, SSH agent)
- Password authentication (obfuscated in profiles.yaml)

Tunnel configuration is stored only as connection metadata.
The tunnel remains active for the duration of the connection
and is closed automatically on disconnect.

---

# Authentication

Supported authentication mechanisms depend on the capabilities of the underlying MySQL driver.

The application should not impose additional authentication restrictions beyond those supported by MySQL.

---

# Authorization

`mydba` never attempts to elevate privileges.

The application operates entirely within the permissions granted to the authenticated MySQL account.

Combined reads (server detection, the Monitoring tick, the InnoDB Status counters) need `SELECT` on `performance_schema` and `sys` and, for InnoDB, the PROCESS privilege. Without them `mydba` falls back to the separate statements it used before and shows the same "unavailable" messages; it never asks for more privileges. The connector's multi-statement mode is never used (MDBA-0030).

Unavailable functionality should fail naturally with the corresponding MySQL error.

---

# SQL Transparency

Every SQL statement executed by the application is written to the SQL log.

This includes:

- User SQL
- Metadata queries
- Monitoring queries
- Administrative queries

The SQL log intentionally contains **only SQL**.

No application logging or debugging information is mixed into this file.

---

# Application Logging

Application logging is separate from SQL logging.

Typical entries include:

- Startup
- Shutdown
- Connect, disconnect, reconnect, and connection lost (profile, host, port,
  vendor, version; never credentials)
- Handled errors (source, category, errno, SQLSTATE, original message)
- Uncaught Python exceptions, including in worker threads, with a traceback
- Run start (version, run id, Python, Textual, mysql-connector, operating
  system, terminal size, and the settings in effect, which contain no secrets)
  and run stop (duration)
- Screen changes with timing, slow or failed data loads (source name, role, row
  count, duration), kill (session id, never the statement), export (format, row
  count, duration, file path), live-update changes, theme, and settings saves
  (changed keys and values)
- UI-thread stalls (length, last screen) and, at `DEBUG`, the Python stack of
  the UI thread
- Debug messages

The application log contains **no SQL text and no row data**. The logging
helpers have no parameter for SQL. Object names and file paths the user chose
are allowed, because they are metadata.

Application logs must never contain passwords. Error messages are passed
through a redaction step that masks `password=`, `pwd=`, and URL user-info
patterns before they are written, by the log formatter itself, so every line and
traceback is covered and a new log call cannot forget it. Connection keyword
arguments are never logged. A failure to open or write the log file is reported
once on `stderr` and never stops the application.

---

# Sensitive Information

The application must never write the following to any log:

- Passwords
- Authentication tokens
- Private keys
- SSL private key contents

Only non-sensitive connection metadata may appear in logs.

---

# SQL Injection

All internally generated SQL should use parameterized queries whenever practical.

Dynamic SQL should be generated only when required and only from validated metadata.

The application never executes arbitrary SQL constructed from untrusted input.

---

# Configuration Files

Configuration files should remain human-readable whenever practical.

Sensitive values should be isolated from ordinary configuration wherever possible.

---

# Production Awareness

Production environments are visually distinguished using the environment color defined by the connection profile.

Recommended mapping:

| Environment | Color |
|-------------|-------|
| Production | Red |
| Stage | Orange |
| QA | Blue |
| Development | Green |

The environment indicator remains visible throughout the session to reduce the risk of accidental execution on the wrong system.

---

# Multiple Sessions

Each application instance connects to a single server, using three connections
to it: `mydba [sql workspace]` (your session), `mydba [tui]`, and `mydba [monitoring]`
(ADR-0008). They share the profile, endpoint, SSL settings, and SSH tunnel, and
all of them appear in the server's process list with those program names.

Working on multiple servers simultaneously is achieved by launching multiple `mydba` instances.

This reduces the risk of confusing active connections and keeps session context isolated.

The tool's own sessions are marked in the Process List. The UI and Monitoring
sessions cannot be killed from `mydba`; killing your SQL Workspace session needs
a strong confirmation. The UI and Monitoring connections never run inside your
transaction and are unaffected by your session settings; their queries stop
waiting after 5 s for locks and 10 s for a `SELECT`.

---

# Passwords in Memory

A password typed at the prompt is kept in process memory for the life of the
process, so the three connections can be opened and reconnected without asking
again.

- It is not stored as plain text by `mydba`: the tool's copy is obfuscated with a
  random key generated for each process, held as bytes, and decoded only at the
  moment of connecting.
- It is never written to disk or to any log.
- Hashing is not possible here, because logging in needs the real password.
- **Limits, stated honestly:** the obfuscation keeps the password out of a
  simple `strings` or `grep` scan of a memory dump, but not from someone who
  analyzes the dump. The MySQL driver itself keeps a plain-text copy inside each
  open connection, and Python cannot wipe a string once it exists.
- `.mylogin.cnf` (`login_path`) remains the recommended way to avoid typing
  passwords.

---

# Error Reporting

Authentication and connection errors should be presented exactly as returned by MySQL whenever practical.

The application should avoid hiding or reinterpreting server error messages.

Every error is shown in one format (see `src/mydba_tui/ui/errors.py`):

```
✖ <Category> (errno N): <original server message, unchanged>
  → <optional hint>
```

- The server's message and errno are always shown as returned. A short hint
  may be added on its own line (for example "Needs the PROCESS privilege."),
  but it never replaces or edits the original (MDBA-0026).
- Hints only inform. They never suggest or run GRANT statements.
- Categories: Connection lost, Cannot connect, Access denied, Unavailable,
  Timed out, Connection busy, Error.
- Errors from the user's own statements in the SQL Workspace are shown exactly
  as before; only a lost connection adds a reconnect hint line.
- Server text is escaped before display so it can never be read as markup.

---

# Future Enhancements

Possible future improvements include:

- OS keychain integration
- Hardware-backed secret storage
- MFA-aware authentication workflows
- Credential providers
- Cloud-native authentication plugins

These enhancements should integrate without changing the existing connection model.

---

# Design Principles

The Security model follows these principles:

- Secure defaults.
- Minimal credential exposure.
- Compatibility with existing MySQL tooling.
- Transparent operation.
- Separate SQL and application logging.
- Least privilege.
- Predictable behavior.
- No hidden security mechanisms.
