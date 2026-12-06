"""
The set of connections a process holds to its one server (ADR-0008).

A :class:`ConnectionSet` owns the three connections (SQL Workspace, UI,
Monitoring), the one SSH tunnel they share, the password vault, and the current
mode:

- ``THREE``: normal. Each role has its own connection.
- ``SINGLE``: the server refused (or the supervisor could not keep) a second
  connection. Every module shares the SQL Workspace connection behind its guard.

The set is plain Python with no UI imports. The app adopts it on the UI thread.
"""

from __future__ import annotations

from enum import StrEnum
from typing import TYPE_CHECKING, Any

from mydba_tui.connection.connector import ConnectionResult, connect
from mydba_tui.connection.guard import ConnectionBusyError
from mydba_tui.connection.roles import ConnectionRole
from mydba_tui.connection.tunnel import create_tunnel
from mydba_tui.connection.vault import PasswordVault
from mydba_tui.logging import log_event

if TYPE_CHECKING:
    from mydba_tui.models.profile import Profile


class ConnectionMode(StrEnum):
    """How the process's connections are arranged."""

    THREE = "three"
    SINGLE = "single"


class ConnectionSet:
    """The Workspace, UI, and Monitoring connections of one profile."""

    def __init__(self, profile: Profile, vault: PasswordVault | None = None) -> None:
        self.profile = profile
        self.vault = vault or PasswordVault()
        self.mode: ConnectionMode = ConnectionMode.THREE
        self.workspace: ConnectionResult | None = None
        self.ui: ConnectionResult | None = None
        self.monitoring: ConnectionResult | None = None
        self.tunnel: Any = None
        self.tunnel_port: int | None = None
        # One-time messages for the user from connect time (shown by the app).
        self.notices: list[str] = []

    # --- Opening ---

    @classmethod
    def open(cls, profile: Profile, password: str = "") -> ConnectionSet:
        """Open the connections for a profile.

        Order: Workspace first (its failure fails the whole connect with the
        original error), then UI (a failure means single-connection mode), then
        Monitoring (a failure leaves Monitoring on the fallback).

        Args:
            profile: The profile to connect.
            password: Password typed at the prompt (falls back to the profile's).

        Raises:
            Exception: The Workspace connection's error (and nothing stays open).
        """
        cset = cls(profile)
        cset.vault.store(password or profile.password)
        try:
            cset._open_tunnel()
            cset.workspace = cset._open_role(ConnectionRole.WORKSPACE)
        except Exception:
            cset.close(raise_if_busy=False)
            raise

        try:
            cset.ui = cset._open_role(ConnectionRole.UI)
        except Exception as exc:
            cset.mode = ConnectionMode.SINGLE
            errno = getattr(exc, "errno", None)
            log_event(
                "UI connection not opened, using single-connection mode: errno=%s type=%s",
                errno if errno is not None else "-",
                type(exc).__name__,
            )
            where = f" (errno {errno})" if errno else ""
            cset.notices.append(
                f"Could not open a second connection{where}. Running in single-connection mode."
            )
            return cset

        try:
            cset.monitoring = cset._open_role(ConnectionRole.MONITORING)
        except Exception as exc:
            log_event(
                "Monitoring connection not opened: errno=%s type=%s",
                getattr(exc, "errno", None) or "-",
                type(exc).__name__,
            )
        return cset

    def _open_tunnel(self) -> None:
        """Start the shared SSH tunnel when the profile has one."""
        tunnel = create_tunnel(self.profile)
        if tunnel is None:
            return
        tunnel.start()
        self.tunnel = tunnel
        self.tunnel_port = tunnel.local_port

    def _open_role(self, role: ConnectionRole) -> ConnectionResult:
        """Open one connection through the shared tunnel (if any)."""
        result = connect(self.profile, self.vault.reveal(), role, self.tunnel_port)
        log_event(
            "Connection opened: role=%s program=%s session=%s",
            role.value,
            _program(role),
            result.session_id or "-",
        )
        return result

    def open_role(self, role: ConnectionRole) -> ConnectionResult:
        """Open a replacement connection for a role (used by the supervisor)."""
        return self._open_role(role)

    # --- Access ---

    def connection_for(self, role: ConnectionRole) -> ConnectionResult | None:
        """The connection in a role's slot (None when it has none)."""
        if role is ConnectionRole.WORKSPACE:
            return self.workspace
        if role is ConnectionRole.UI:
            return self.ui
        return self.monitoring

    def tool_connection(self) -> ConnectionResult | None:
        """The connection the UI thread uses (the Workspace's in single mode)."""
        return self.ui or self.workspace

    def session_ids(self) -> dict[ConnectionRole, int]:
        """MySQL session IDs of the open connections, by role."""
        ids: dict[ConnectionRole, int] = {}
        for role in ConnectionRole:
            conn = self.connection_for(role)
            if conn is not None and conn.session_id:
                ids[role] = conn.session_id
        return ids

    def is_busy(self) -> bool:
        """True while the user's statement holds the Workspace connection."""
        return self.workspace is not None and self.workspace.is_busy()

    # --- Changing ---

    def replace(
        self, role: ConnectionRole, new: ConnectionResult | None
    ) -> ConnectionResult | None:
        """Put a connection into a role's slot and return the old one (not closed)."""
        old = self.connection_for(role)
        if role is ConnectionRole.WORKSPACE:
            self.workspace = new
        elif role is ConnectionRole.UI:
            self.ui = new
            self.mode = ConnectionMode.THREE if new is not None else ConnectionMode.SINGLE
        else:
            self.monitoring = new
        return old

    def fall_back_to_single(self) -> ConnectionResult | None:
        """Drop the UI connection and share the Workspace's. Returns the old UI one."""
        return self.replace(ConnectionRole.UI, None)

    # --- Closing ---

    def close(self, *, raise_if_busy: bool = True) -> None:
        """Close Monitoring, UI, Workspace, then the tunnel.

        Args:
            raise_if_busy: Refuse (before closing anything) while a statement
                holds the Workspace connection.

        Raises:
            ConnectionBusyError: A statement is still running.
        """
        if raise_if_busy and self.is_busy():
            raise ConnectionBusyError()
        for conn in (self.monitoring, self.ui, self.workspace):
            if conn is None:
                continue
            try:
                conn.close()
            except Exception:
                pass
        self.monitoring = self.ui = self.workspace = None
        if self.tunnel is not None:
            try:
                self.tunnel.stop()
            except Exception:
                pass
            self.tunnel = None
            self.tunnel_port = None


def _program(role: ConnectionRole) -> str:
    from mydba_tui.connection.roles import PROGRAM_NAME

    return PROGRAM_NAME[role]
