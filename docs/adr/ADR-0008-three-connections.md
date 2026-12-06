# ADR-0008: One Server, Three Connections

- **Status:** Accepted (2026-12-06, `connection-model` spec)
- **Date:** 2026-12-06
- **Supersedes in part:** [ADR-0002](ADR-0002-one-process-one-connection.md) (the "exactly one database connection" rule)

---

# Context

ADR-0002 chose one connection per process to match the `mysql` client and keep the model simple.

In daily use one connection causes four problems:

- A long statement in the SQL Workspace blocks the rest of the tool ("Connection busy").
- The tool's own queries run inside the user's transaction and with the user's session settings, and the Process List cannot tell the user's session from the tool's.
- One failure (a killed statement, a dropped connection) stops everything.
- Monitoring can only sample while its screen is shown, so graphs have gaps.

A connection guard (`error-handling-polish`, MDBA-0026) had to be added because concurrent use of one connection crashes the MySQL C driver.

---

# Decision

A `mydba` process still connects to **exactly one server**. It opens **three connections** to it, each with its own job and a recognizable `program_name`:

| Connection | `program_name` | Used by |
|---|---|---|
| SQL Workspace | `mydba [sql workspace]` | The user's statements (execute, EXPLAIN, export). This is the user's session. |
| UI | `mydba [tui]` | Object Browser, Administration detail views and kills, autocomplete, server detection, cancel. |
| Monitoring | `mydba [monitoring]` | Background sampling for the Monitoring dashboard and all Administration data loading (first load, `R`, live refresh), on worker threads. |

Rules:

- All connections use the same profile, endpoint, SSL settings, SSH tunnel, and init command.
- The UI and Monitoring connections carry fixed limits (`lock_wait_timeout` 5 s, `innodb_lock_wait_timeout` 5 s, `max_execution_time` 10 s) so tool queries never wait long behind the user's locks.
- The UI and Monitoring connections reconnect automatically (10 attempts, 1 to 15 s backoff) and stop at once on access errors. The SQL Workspace connection reconnects only when the user asks, because it carries session state (transaction, variables, temporary tables). A manual reconnect drops all three connections and opens three new ones, giving a fresh session.
- If the UI connection cannot be opened or kept, the tool falls back to **single-connection mode**: every module shares the SQL Workspace connection behind the guard, as before. If only the Monitoring connection is missing, Monitoring and the Administration data loading fall back to the UI connection.
- The tool's sessions are marked with icons in their own column in the Process List and the lock and transaction tabs (orange `▶` your session, orange `◆` the tool's other two, gray `●` all others). The UI and Monitoring sessions cannot be killed. `KILL QUERY` on the Workspace session is allowed with a confirmation, and `F9` cancels the running statement.
- A password typed at the prompt is kept in memory for reconnects in obfuscated form (random per-process key), never on disk.

The guard stays on every connection as a safety net.

---

# Kept from ADR-0002

- One server per process. No connection switching and no tabs.
- Reconnect always goes to the same profile.
- Changing servers starts a new process.
- No ambiguity about which server you are on.

---

# Consequences

- Each user holds three server connections, which count against `max_user_connections` and `max_connections`. Single-connection mode keeps the tool usable when the server refuses them.
- The tool's own queries no longer run inside the user's transaction or session settings.
- Monitoring graphs are filled in the background after the first time the dashboard is opened.
- The SQL log source and the application log name the connection that ran each statement.

---

# Alternatives Considered

## Keep one connection and the guard

Rejected. It cannot remove the problems above.

## Two connections (Workspace and tool)

Rejected. Monitoring would share the UI thread, could not sample in the background, and its queries would still compete with browsing.

## A connection pool

Rejected. No role needs more than one connection.

## Multiple servers in one process

Still rejected (ADR-0002).
