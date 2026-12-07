"""
Connection roles (ADR-0008).

A ``mydba`` process connects to one server with three connections, each with its
own job and a recognizable ``program_name``:

- ``WORKSPACE``: the user's SQL session (``mydba [sql workspace]``).
- ``UI``: the Object Browser, details, kills, and autocomplete (``mydba [tui]``).
- ``MONITORING``: background sampling and Administration data loading
  (``mydba [monitoring]``).

The UI and Monitoring connections carry fixed limits so tool queries never wait
long behind the user's locks.
"""

from __future__ import annotations

import time
from enum import StrEnum
from typing import Any

from mydba_tui.logging import log_event, log_sql
from mydba_tui.services.sql_loader import tag_sql


class ConnectionRole(StrEnum):
    """What a connection is used for."""

    WORKSPACE = "workspace"
    UI = "ui"
    MONITORING = "monitoring"


# The program is "mydba"; the bracket names the module that owns the connection, so
# the Program column of the process list reads "mydba [tui]" and so on.
PROGRAM_NAME: dict[ConnectionRole, str] = {
    ConnectionRole.WORKSPACE: "mydba [sql workspace]",
    ConnectionRole.UI: "mydba [tui]",
    ConnectionRole.MONITORING: "mydba [monitoring]",
}

# Human-readable names for messages and the status bar.
ROLE_LABEL: dict[ConnectionRole, str] = {
    ConnectionRole.WORKSPACE: "SQL Workspace",
    ConnectionRole.UI: "UI",
    ConnectionRole.MONITORING: "Monitoring",
}

# Applied on the UI and Monitoring connections only, after the init command, so
# they always win. (name, value); max_execution_time is in milliseconds and only
# affects SELECT statements.
TOOL_LIMITS: tuple[tuple[str, int], ...] = (
    ("lock_wait_timeout", 5),
    ("innodb_lock_wait_timeout", 5),
    ("max_execution_time", 10_000),
)

# Roles that carry the tool limits.
LIMITED_ROLES = frozenset({ConnectionRole.UI, ConnectionRole.MONITORING})


def apply_tool_limits(connection: Any, role: ConnectionRole) -> list[str]:
    """Set the fixed tool limits on a connection.

    One ``SET SESSION a = .., b = .., c = ..`` (one round trip). If the server
    rejects it (for example ``max_execution_time`` on MariaDB, error 1193), the
    variables are set one by one, so a server that lacks one does not lose the
    others. Failed variables are logged once and skipped.

    Args:
        connection: The raw driver connection.
        role: The connection's role (used for the SQL log source).

    Returns:
        The names of the variables that could not be set.
    """
    combined = ", ".join(f"{name} = {int(value)}" for name, value in TOOL_LIMITS)
    if _set_session(connection, role, combined) is None:
        return []
    failed: list[str] = []
    for name, value in TOOL_LIMITS:
        exc = _set_session(connection, role, f"{name} = {int(value)}")
        if exc is not None:
            failed.append(name)
            log_event(
                "Tool limit not applied: role=%s variable=%s error=%s",
                role.value,
                name,
                type(exc).__name__,
            )
    return failed


def _set_session(connection: Any, role: ConnectionRole, assignments: str) -> Exception | None:
    """Send one ``SET SESSION``; return the error, or None when it worked."""
    sql = tag_sql(f"SET SESSION {assignments}")
    start = time.perf_counter()
    error: Exception | None = None
    try:
        cursor = connection.cursor()
        try:
            cursor.execute(sql)
        finally:
            cursor.close()
    except Exception as exc:
        error = exc
    log_sql(sql, time.perf_counter() - start, f"{role.value}.setup")
    return error
