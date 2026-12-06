"""
The tool's own sessions.

``mydba`` holds up to three sessions on the server (ADR-0008). The registry maps
their MySQL session IDs to roles so the Process List and the lock and transaction
tabs can mark them, and so the kill rules never let the tool kill itself. It works
from the IDs the app knows, not from ``performance_schema``, so it also works when
``session_connect_attrs`` is unavailable.
"""

from __future__ import annotations

from dataclasses import dataclass

from mydba_tui.connection.connection_set import ConnectionMode
from mydba_tui.connection.roles import ConnectionRole

WORKSPACE_MARK = "▶"
TOOL_MARK = "◆"
OTHER_MARK = "●"

# Rich styles. The tool's own sessions are orange so they stand out; every other
# session gets a quiet gray circle. More kinds (for example MySQL or Aurora internal
# sessions) can get their own glyph and color later in :meth:`SessionRegistry.icon`.
TOOL_STYLE = "bold dark_orange"
OTHER_STYLE = "grey50"

_LABELS = {
    ConnectionRole.WORKSPACE: "your SQL Workspace session",
    ConnectionRole.UI: "mydba UI session",
    ConnectionRole.MONITORING: "mydba Monitoring session",
}

LEGEND = (
    f"{WORKSPACE_MARK} your SQL Workspace session  {TOOL_MARK} mydba tool sessions  "
    f"{OTHER_MARK} other sessions"
)


class SessionRegistry:
    """Maps session IDs of the tool's connections to their roles."""

    def __init__(self) -> None:
        self._roles: dict[int, ConnectionRole] = {}

    def set(self, ids: dict[ConnectionRole, int]) -> None:
        """Replace the registry (called after every connect and reconnect)."""
        self._roles = {sid: role for role, sid in ids.items() if sid}

    def clear(self) -> None:
        """Forget all sessions (on disconnect)."""
        self._roles = {}

    def role_of(self, session_id: int | None) -> ConnectionRole | None:
        """The role of one of the tool's own sessions, else None."""
        if not session_id:
            return None
        return self._roles.get(int(session_id))

    def label(self, session_id: int | None) -> str | None:
        """A phrase naming the session ("mydba UI session"), or None."""
        role = self.role_of(session_id)
        return _LABELS[role] if role is not None else None

    def marker(self, session_id: int | None) -> tuple[str, str] | None:
        """``(glyph, rich style)`` for a tool session, or None.

        The glyph differs by kind, so the mark does not depend on color alone.
        """
        role = self.role_of(session_id)
        if role is None:
            return None
        if role is ConnectionRole.WORKSPACE:
            return WORKSPACE_MARK, TOOL_STYLE
        return TOOL_MARK, TOOL_STYLE

    def icon(self, session_id: int | None) -> tuple[str, str]:
        """``(glyph, rich style)`` for the icon column: every session gets one.

        The tool's own sessions get their orange glyph, any other session a gray
        circle.
        """
        return self.marker(session_id) or (OTHER_MARK, OTHER_STYLE)

    def mark_text(self, session_id: int | None) -> str:
        """The glyph for a session as plain text ('' for other sessions)."""
        mark = self.marker(session_id)
        return mark[0] if mark else ""

    @property
    def any_marked(self) -> bool:
        """True when at least one session is registered."""
        return bool(self._roles)


@dataclass(frozen=True, slots=True)
class KillDecision:
    """What may be done to a session.

    Attributes:
        allowed: False when the kill must be refused.
        reason: Why it is refused (shown to the user), or "".
        warning: Extra text for the confirmation dialog (own Workspace session).
    """

    allowed: bool
    reason: str = ""
    warning: str = ""


def check_kill(
    registry: SessionRegistry,
    session_id: int,
    *,
    query_only: bool,
    mode: ConnectionMode = ConnectionMode.THREE,
) -> KillDecision:
    """Apply the kill rules (requirements story 6).

    - The UI and Monitoring sessions are never killed.
    - The user's SQL Workspace session may be cancelled (``KILL QUERY``) or ended
      (``KILL``), each with a clear confirmation.
    - In single-connection mode the Workspace session is the only connection the
      tool has, so neither kill is offered for it.
    - Any other session is allowed.
    """
    role = registry.role_of(session_id)
    if role is None:
        return KillDecision(True)
    if role in (ConnectionRole.UI, ConnectionRole.MONITORING):
        return KillDecision(False, "Refusing to kill mydba's own tool session.")
    if mode is ConnectionMode.SINGLE:
        return KillDecision(
            False,
            "This is mydba's only connection (single-connection mode); it cannot kill it.",
        )
    if query_only:
        return KillDecision(
            True,
            warning="This is your own SQL Workspace session. This cancels the running statement.",
        )
    return KillDecision(
        True,
        warning=(
            "This ends your own SQL session: an open transaction is rolled back, and session "
            "settings and temporary tables are lost."
        ),
    )
