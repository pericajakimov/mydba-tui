"""Tests for the Reconnect feature's endpoint-comparison logic.

The endpoint decision drives whether a new connection preserves the SQL
workspace session (same host/port/user) or rotates the log and clears the
editor (a genuine profile switch).
"""

from mydba_tui.app import MyDBAApp
from mydba_tui.models.profile import Profile


def _profile(**overrides: object) -> Profile:
    """Build a Profile with sensible defaults, overriding named fields."""
    base = {
        "name": "primary",
        "host": "db1.example.com",
        "port": 3306,
        "username": "dba",
    }
    base.update(overrides)
    return Profile(**base)  # type: ignore[arg-type]


def test_same_endpoint_identical_profiles() -> None:
    """Two profiles with the same host/port/user are the same endpoint."""
    a = _profile()
    b = _profile()
    assert MyDBAApp._same_endpoint(a, b) is True


def test_same_endpoint_ignores_name_and_environment() -> None:
    """Endpoint identity ignores profile name and environment."""
    a = _profile(name="primary", environment="prod")
    b = _profile(name="renamed", environment="dev")
    assert MyDBAApp._same_endpoint(a, b) is True


def test_different_host_is_different_endpoint() -> None:
    """A different host is a different endpoint."""
    a = _profile(host="db1.example.com")
    b = _profile(host="db2.example.com")
    assert MyDBAApp._same_endpoint(a, b) is False


def test_different_port_is_different_endpoint() -> None:
    """A different port is a different endpoint."""
    a = _profile(port=3306)
    b = _profile(port=3307)
    assert MyDBAApp._same_endpoint(a, b) is False


def test_different_username_is_different_endpoint() -> None:
    """A different username is a different endpoint (fresh session context)."""
    a = _profile(username="dba")
    b = _profile(username="readonly")
    assert MyDBAApp._same_endpoint(a, b) is False


def test_none_previous_is_not_same_endpoint() -> None:
    """No previous profile (first connect) is never a same-endpoint reconnect."""
    assert MyDBAApp._same_endpoint(None, _profile()) is False


def test_both_none_is_not_same_endpoint() -> None:
    """Two missing profiles are not considered the same endpoint."""
    assert MyDBAApp._same_endpoint(None, None) is False


def test_workspace_has_reconnect_binding() -> None:
    """SQL workspace exposes reconnect via ctrl+shift+x (editor-safe)."""
    from mydba_tui.ui.screens.workspace import WorkspaceScreen

    keys = [b.key for b in WorkspaceScreen.BINDINGS]
    assert "ctrl+shift+x" in keys


def test_main_workspace_has_reconnect_binding() -> None:
    """Object browser exposes reconnect via the bare 'x' key."""
    from mydba_tui.ui.screens.main_workspace import MainWorkspaceScreen

    keys = [b.key for b in MainWorkspaceScreen.BINDINGS]
    assert "x" in keys


# --- Connection-lost state ---------------------------------------------------


class _Bar:
    def __init__(self) -> None:
        self.status_text = ""


class _FakeLostApp:
    """Minimal stand-in exposing what mark_connection_lost touches."""

    _LOST_MARKER = MyDBAApp._LOST_MARKER

    def __init__(self) -> None:
        self.connection_lost = False
        self.connection_status = "PROD db1 | MySQL 8.4"
        self._connection_status_ok = ""
        self.pushed = 0

    def _push_status_text(self) -> None:
        self.pushed += 1


def test_mark_connection_lost_sets_flag_and_status_once() -> None:
    from mydba_tui.services.errors import classify

    app = _FakeLostApp()
    err = classify(ConnectionResetError("reset"), "administration.x")
    MyDBAApp.mark_connection_lost(app, err)  # type: ignore[arg-type]
    assert app.connection_lost is True
    assert app.connection_status.startswith("[red]● Connection lost[/red]  ")
    assert app.connection_status.endswith("PROD db1 | MySQL 8.4")
    assert app._connection_status_ok == "PROD db1 | MySQL 8.4"
    assert app.pushed == 1

    # A second failure does not stack the marker or repeat the push.
    MyDBAApp.mark_connection_lost(app, err)  # type: ignore[arg-type]
    assert app.connection_status.count("Connection lost") == 1
    assert app.pushed == 1


def test_administration_and_monitoring_have_reconnect_binding() -> None:
    from mydba_tui.ui.screens.administration import AdministrationScreen
    from mydba_tui.ui.screens.monitoring import MonitoringScreen

    for screen in (AdministrationScreen, MonitoringScreen):
        by_key = {b.key: b.action for b in screen.BINDINGS}
        assert by_key.get("x") == "reconnect"
        assert hasattr(screen, "reload_after_reconnect")


def test_reconnect_key_does_not_conflict_with_view_bindings() -> None:
    """No Administration or Monitoring view binds X, so the screen binding wins."""
    from textual.screen import Screen
    from textual.widget import Widget

    import mydba_tui.ui.screens.administration as admin
    import mydba_tui.ui.screens.monitoring as mon

    offenders: list[str] = []
    for module in (admin, mon):
        for obj in vars(module).values():
            if (
                isinstance(obj, type)
                and issubclass(obj, Widget)
                and not issubclass(obj, Screen)
                and obj.__module__ == module.__name__
            ):
                for binding in getattr(obj, "BINDINGS", []):
                    if str(getattr(binding, "key", "")).lower() == "x":
                        offenders.append(obj.__name__)
    assert offenders == []
