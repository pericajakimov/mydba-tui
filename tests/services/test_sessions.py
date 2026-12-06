"""Tests for the tool-session registry and kill rules."""

from mydba_tui.connection.connection_set import ConnectionMode
from mydba_tui.connection.roles import ConnectionRole as R
from mydba_tui.services.sessions import SessionRegistry, check_kill


def _registry() -> SessionRegistry:
    reg = SessionRegistry()
    reg.set({R.WORKSPACE: 11, R.UI: 12, R.MONITORING: 13})
    return reg


def test_roles_labels_and_markers() -> None:
    reg = _registry()
    assert reg.role_of(11) is R.WORKSPACE
    assert reg.role_of(999) is None
    assert reg.role_of(None) is None
    assert reg.label(11) == "your SQL Workspace session"
    assert reg.label(12) == "mydba UI session"
    assert reg.label(13) == "mydba Monitoring session"
    assert reg.label(5) is None
    # Different glyphs, so the mark never depends on color alone.
    assert reg.marker(11) and reg.marker(11)[0] == "▶"
    assert reg.marker(12) and reg.marker(12)[0] == "◆"
    assert reg.marker(13) == reg.marker(12)
    assert reg.marker(5) is None
    assert reg.mark_text(5) == ""


def test_set_replaces_and_clear_forgets() -> None:
    reg = _registry()
    reg.set({R.WORKSPACE: 21})
    assert reg.role_of(11) is None and reg.role_of(21) is R.WORKSPACE
    reg.clear()
    assert not reg.any_marked


def test_other_sessions_are_allowed() -> None:
    reg = _registry()
    for query_only in (True, False):
        d = check_kill(reg, 500, query_only=query_only)
        assert d.allowed and d.warning == ""


def test_tool_sessions_are_refused() -> None:
    reg = _registry()
    for sid in (12, 13):
        for query_only in (True, False):
            d = check_kill(reg, sid, query_only=query_only)
            assert not d.allowed and "tool session" in d.reason


def test_workspace_session_needs_a_warning() -> None:
    reg = _registry()
    q = check_kill(reg, 11, query_only=True)
    k = check_kill(reg, 11, query_only=False)
    assert q.allowed and "cancels the running statement" in q.warning
    assert k.allowed and "rolled back" in k.warning and "temporary tables" in k.warning


def test_single_mode_refuses_the_workspace_session() -> None:
    reg = SessionRegistry()
    reg.set({R.WORKSPACE: 11})
    for query_only in (True, False):
        d = check_kill(reg, 11, query_only=query_only, mode=ConnectionMode.SINGLE)
        assert not d.allowed and "single-connection" in d.reason
