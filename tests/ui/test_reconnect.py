"""Tests for the Reconnect feature's endpoint-comparison logic.

The endpoint decision drives whether a new connection preserves the SQL
workspace session (same host/port/user) or rotates the log and clears the
editor (a genuine profile switch).
"""

from typing import Any

from mydba_tui.app import _OK, LostState, MyDBAApp, build_status_text
from mydba_tui.connection import ConnectionMode, ConnectionRole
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


def test_same_endpoint_ignores_name_and_group() -> None:
    """Endpoint identity ignores profile name and group."""
    a = _profile(name="primary", group="PROD")
    b = _profile(name="renamed", group="DEV")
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
    """SQL workspace exposes reconnect in its F2 menu (letters would type in the editor)."""
    from mydba_tui.ui.screens.workspace import WorkspaceScreen

    assert hasattr(WorkspaceScreen, "action_reconnect")
    assert "reconnect" not in [b.action for b in WorkspaceScreen.BINDINGS]


def test_main_workspace_has_reconnect_binding() -> None:
    """Object browser exposes reconnect via the bare 'x' key."""
    from mydba_tui.ui.screens.main_workspace import MainWorkspaceScreen

    keys = [b.key for b in MainWorkspaceScreen.BINDINGS]
    assert "x" in keys


# --- Connection-lost state ---------------------------------------------------


class _FakeSupervisor:
    def __init__(self, accept: bool = True) -> None:
        self.accept = accept
        self.lost_roles: list[ConnectionRole] = []

    def notify_lost(self, role: ConnectionRole) -> bool:
        self.lost_roles.append(role)
        # Like the real supervisor: never the Workspace role.
        return self.accept and role is not ConnectionRole.WORKSPACE


class _FakeApp:
    """Minimal stand-in exposing what the connection-state methods touch."""

    is_lost = MyDBAApp.is_lost
    tool_role = MyDBAApp.tool_role
    connection_lost = MyDBAApp.connection_lost
    connection_status = MyDBAApp.connection_status

    def __init__(self, mode: ConnectionMode = ConnectionMode.THREE) -> None:
        self.connection_mode = mode
        self.lost = {role: _OK for role in ConnectionRole}
        self._status_base = "PROD db1 | MySQL 8.4"
        self.workspace_connection = None
        self.supervisor: Any = _FakeSupervisor()
        self.pushed = 0
        self.notices: list[str] = []

    def _push_status_text(self) -> None:
        self.pushed += 1

    def notify(self, message: str, **kwargs: Any) -> None:
        self.notices.append(message)


def _lost_err() -> Any:
    from mydba_tui.services.errors import classify

    return classify(ConnectionResetError("reset"), "administration.x")


def test_ui_loss_is_retried_by_the_supervisor_and_logged_once() -> None:
    app = _FakeApp()
    err = _lost_err()
    MyDBAApp.mark_connection_lost(app, err)  # type: ignore[arg-type]
    assert app.lost[ConnectionRole.UI].kind == "reconnecting"
    assert app.connection_lost is True  # the UI thread's connection
    assert app.supervisor.lost_roles == [ConnectionRole.UI]
    assert app.pushed == 1
    # A second failure of the same role does not repeat anything.
    MyDBAApp.mark_connection_lost(app, err)  # type: ignore[arg-type]
    assert app.supervisor.lost_roles == [ConnectionRole.UI]
    assert app.pushed == 1


def test_workspace_loss_is_not_retried_and_does_not_stop_the_tool() -> None:
    app = _FakeApp()
    app.supervisor = _FakeSupervisor(accept=False)  # the supervisor never takes the Workspace
    MyDBAApp.mark_connection_lost(app, _lost_err(), ConnectionRole.WORKSPACE)  # type: ignore[arg-type]
    assert app.lost[ConnectionRole.WORKSPACE].kind == "lost"
    assert app.connection_lost is False  # UI connection is fine
    assert app.is_lost(ConnectionRole.WORKSPACE)


def test_single_mode_maps_ui_loss_to_the_workspace_connection() -> None:
    app = _FakeApp(ConnectionMode.SINGLE)
    MyDBAApp.mark_connection_lost(app, _lost_err(), ConnectionRole.UI)  # type: ignore[arg-type]
    assert app.lost[ConnectionRole.WORKSPACE].kind == "lost"
    assert app.connection_lost is True


def test_default_role_is_the_ui_threads_connection() -> None:
    app = _FakeApp(ConnectionMode.SINGLE)
    MyDBAApp.mark_connection_lost(app, _lost_err())  # type: ignore[arg-type]
    assert app.lost[ConnectionRole.WORKSPACE].kind == "lost"


def test_status_text_names_the_lost_connection_session_and_mode() -> None:
    base = "PROD db1 | MySQL 8.4"
    ok = {role: _OK for role in ConnectionRole}
    text = build_status_text(base, session_id=123, mode=ConnectionMode.THREE, lost=ok)
    assert text == f"{base} | SQL session #123"

    lost = dict(ok)
    lost[ConnectionRole.UI] = LostState("reconnecting", 3, 10)
    text = build_status_text(base, session_id=123, mode=ConnectionMode.THREE, lost=lost)
    assert text.startswith("[yellow]● UI connection lost, reconnecting (3/10)[/yellow]")
    assert text.endswith("| SQL session #123")

    lost = dict(ok)
    lost[ConnectionRole.WORKSPACE] = LostState("lost")
    text = build_status_text(base, session_id=0, mode=ConnectionMode.THREE, lost=lost)
    assert "SQL Workspace connection lost" in text and "SQL session" not in text

    text = build_status_text(base, session_id=9, mode=ConnectionMode.SINGLE, lost=ok)
    assert "single-connection mode" in text

    assert build_status_text("", session_id=9, mode=ConnectionMode.SINGLE, lost=ok) == ""


class _FakeSet:
    """Stands in for the ConnectionSet in the supervisor callbacks."""

    def __init__(self) -> None:
        self.mode = ConnectionMode.THREE
        self.replaced: list[tuple[ConnectionRole, Any]] = []
        self.old = _Closable()

    def replace(self, role: ConnectionRole, new: Any) -> Any:
        self.replaced.append((role, new))
        return self.old

    def fall_back_to_single(self) -> Any:
        self.mode = ConnectionMode.SINGLE
        return self.old


class _Closable:
    def __init__(self) -> None:
        self.closed = False

    def close(self) -> None:
        self.closed = True


class _CallbackApp(_FakeApp):
    _close_quietly = staticmethod(MyDBAApp._close_quietly)

    def __init__(self) -> None:
        super().__init__()
        self.connections: Any = _FakeSet()
        self.synced = 0
        self.reloaded = 0
        self.invalidated = 0
        self.monitoring_changed = 0

    def _sync_connections(self) -> None:
        self.synced += 1
        self.connection_mode = self.connections.mode

    def _invalidate_metadata_caches(self) -> None:
        self.invalidated += 1

    def _monitoring_connection_changed(self) -> None:
        self.monitoring_changed += 1

    def _reload_visible_screen(self) -> None:
        self.reloaded += 1


def test_restored_connection_replaces_the_slot_and_reloads() -> None:
    app = _CallbackApp()
    app.lost[ConnectionRole.UI] = LostState("reconnecting", 2, 10)
    new = _Closable()
    MyDBAApp.on_role_restored(app, ConnectionRole.UI, new)  # type: ignore[arg-type]
    assert app.connections.replaced == [(ConnectionRole.UI, new)]
    assert app.connections.old.closed
    assert not app.is_lost(ConnectionRole.UI)
    assert app.reloaded == 1 and app.invalidated == 1


def test_restored_monitoring_tells_the_sampler() -> None:
    app = _CallbackApp()
    MyDBAApp.on_role_restored(app, ConnectionRole.MONITORING, _Closable())  # type: ignore[arg-type]
    assert app.monitoring_changed == 1 and app.invalidated == 0


def test_ui_give_up_with_workspace_alive_switches_to_single_mode() -> None:
    app = _CallbackApp()
    app.lost[ConnectionRole.UI] = LostState("reconnecting", 10, 10)
    MyDBAApp.on_role_gave_up(app, ConnectionRole.UI, None)  # type: ignore[arg-type]
    assert app.connection_mode is ConnectionMode.SINGLE
    assert app.connections.old.closed  # no half-open connection left behind
    assert not app.is_lost(ConnectionRole.UI)
    assert any("single-connection mode" in n for n in app.notices)


def test_ui_give_up_with_workspace_lost_reports_unreachable() -> None:
    app = _CallbackApp()
    app.lost[ConnectionRole.WORKSPACE] = LostState("lost")
    app.lost[ConnectionRole.UI] = LostState("reconnecting", 10, 10)
    MyDBAApp.on_role_gave_up(app, ConnectionRole.UI, None)  # type: ignore[arg-type]
    assert app.connection_mode is ConnectionMode.THREE
    assert app.lost[ConnectionRole.UI].kind == "lost"
    assert any("unreachable" in n for n in app.notices)


def test_monitoring_give_up_falls_back_to_the_ui_connection() -> None:
    app = _CallbackApp()
    app.lost[ConnectionRole.MONITORING] = LostState("reconnecting", 10, 10)
    MyDBAApp.on_role_gave_up(app, ConnectionRole.MONITORING, None)  # type: ignore[arg-type]
    assert app.connection_mode is ConnectionMode.THREE
    assert app.monitoring_changed == 1
    assert any("UI connection" in n for n in app.notices)


# --- Manual reconnect ---------------------------------------------------------


class _ReconnectApp:
    """What MyDBAApp.reconnect touches."""

    refuse_if_connection_busy = staticmethod(lambda action: False)
    is_lost = MyDBAApp.is_lost

    def __init__(self, workspace_alive: bool = True) -> None:
        self.active_profile: Any = _profile()
        self.workspace_connection: Any = object() if workspace_alive else None
        self.lost = {role: _OK for role in ConnectionRole}
        self.pushed_screens: list[Any] = []
        self.started: list[Any] = []
        self.notices: list[str] = []

    def push_screen(self, screen: Any, callback: Any = None) -> None:
        self.pushed_screens.append((screen, callback))

    def notify(self, message: str, **kwargs: Any) -> None:
        self.notices.append(message)

    def _reconnect_worker(self, profile: Any) -> None:
        self.started.append(profile)

    def reconnect(self, **kwargs: Any) -> None:
        MyDBAApp.reconnect(self, **kwargs)  # type: ignore[arg-type]


def test_reconnect_from_the_workspace_never_asks() -> None:
    app = _ReconnectApp()
    app.reconnect(from_workspace=True)
    assert len(app.started) == 1 and app.pushed_screens == []


def test_reconnect_elsewhere_asks_while_the_workspace_is_alive() -> None:
    app = _ReconnectApp()
    app.reconnect()
    assert app.started == [] and len(app.pushed_screens) == 1
    _screen, callback = app.pushed_screens[0]
    callback(False)
    assert app.started == []
    callback(True)  # confirmed: reconnects without asking again
    assert len(app.started) == 1 and len(app.pushed_screens) == 1


def test_reconnect_elsewhere_does_not_ask_when_the_workspace_is_lost_or_absent() -> None:
    app = _ReconnectApp()
    app.lost[ConnectionRole.WORKSPACE] = LostState("lost")
    app.reconnect()
    assert len(app.started) == 1 and app.pushed_screens == []

    app = _ReconnectApp(workspace_alive=False)
    app.reconnect()
    assert len(app.started) == 1


def test_reconnect_without_a_profile_opens_the_profiles_screen() -> None:
    app = _ReconnectApp()
    app.active_profile = None
    app.reconnect()
    assert app.pushed_screens == [("profiles", None)] and app.started == []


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
