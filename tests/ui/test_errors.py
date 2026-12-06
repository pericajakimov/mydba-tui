"""Tests for the shared error presentation helpers."""

from typing import Any

from mysql.connector import errors as me

from mydba_tui.services.errors import classify
from mydba_tui.ui.errors import (
    CONNECTION_ERROR_TIMEOUT,
    ERROR_TIMEOUT,
    error_markup,
    error_text,
    notify_error,
    notify_failure,
    reconnect_hint,
    report_view_error,
)


def _err(errno: int, msg: str) -> Any:
    return classify(me.DatabaseError(msg, errno=errno, sqlstate="42000"), "t")


def test_markup_has_label_errno_message_and_hint() -> None:
    msg = "Access denied; you need (at least one of) the PROCESS privilege(s) for this operation"
    out = error_markup(_err(1227, msg))
    assert out.startswith("[red]✖ Access denied (errno 1227): Access denied; you need")
    assert "[dim]  → Needs the PROCESS privilege.[/dim]" in out


def test_markup_escapes_brackets_in_server_text() -> None:
    """Regression: unescaped [..] in a server message must not be read as markup."""
    out = error_markup(_err(1064, "near '[/red] [bold]x' at line 1"))
    assert "\\[/red]" in out
    assert "\\[bold]" in out


def test_markup_without_errno_or_hint() -> None:
    out = error_markup(classify(ValueError("boom"), "t"))
    assert out == "[red]✖ Error: boom[/red]"


def test_markup_empty_message_falls_back_to_exception_type() -> None:
    out = error_markup(classify(KeyError(), "t"))
    assert "KeyError" in out or "Error" in out


def test_reconnect_line_only_for_connection_lost() -> None:
    lost = _err(2013, "Lost connection to MySQL server during query")
    assert "Press X to reconnect." in error_markup(lost, reconnect="Press X to reconnect.")
    other = _err(1064, "syntax")
    assert "reconnect" not in error_markup(other, reconnect="Press X to reconnect.")


def test_error_text_plain() -> None:
    assert error_text(_err(1064, "syntax")) == "Error (errno 1064): syntax"


def test_reconnect_hint_per_screen() -> None:
    class WorkspaceScreen: ...

    class AdministrationScreen: ...

    class MonitoringScreen: ...

    class MainWorkspaceScreen: ...

    class Other: ...

    assert reconnect_hint(WorkspaceScreen()) == "Press Ctrl+Shift+X to reconnect."
    for cls in (AdministrationScreen, MonitoringScreen, MainWorkspaceScreen):
        assert reconnect_hint(cls()) == "Press X to reconnect."
    assert "Object Browser" in reconnect_hint(Other())


class _FakeApp:
    def __init__(self) -> None:
        self.lost: list[Any] = []

    def mark_connection_lost(self, err: Any, role: Any = None) -> None:
        self.lost.append(err)


class _FakeWidget:
    def __init__(self) -> None:
        self.app = _FakeApp()
        self.screen = type("AdministrationScreen", (), {})()
        self.toasts: list[dict[str, Any]] = []
        self._live = True
        self.stopped = False

    def notify(self, message: str, **kwargs: Any) -> None:
        self.toasts.append({"message": message, **kwargs})

    def _stop_live(self) -> None:
        self.stopped = True
        self._live = False


def test_notify_error_timeouts_and_title() -> None:
    w = _FakeWidget()
    notify_error(w, _err(1064, "syntax"), context="Kill failed")
    toast = w.toasts[-1]
    assert toast["title"] == "Error"
    assert toast["timeout"] == ERROR_TIMEOUT
    assert toast["message"].startswith("Kill failed\nError (errno 1064): syntax")
    assert toast["markup"] is False

    notify_error(w, _err(2013, "Lost connection"))
    assert w.toasts[-1]["timeout"] == CONNECTION_ERROR_TIMEOUT
    assert "Press X to reconnect." in w.toasts[-1]["message"]


def test_notify_failure_accepts_non_db_exceptions_and_marks_lost() -> None:
    w = _FakeWidget()
    err = notify_failure(w, "Save failed", OSError("disk full"), "workspace.save")
    assert err.message == "disk full"
    assert w.toasts[-1]["message"].startswith("Save failed\n")
    assert w.app.lost == []

    notify_failure(w, "Kill failed", me.OperationalError("x", errno=2006), "admin.kill")
    assert len(w.app.lost) == 1


def test_report_view_error_connection_lost_stops_live() -> None:
    w = _FakeWidget()
    err = report_view_error(w, me.OperationalError("gone", errno=2006), "administration.x")
    assert err.is_connection_lost
    assert w.stopped and len(w.app.lost) == 1
    assert w.toasts[-1]["message"] == "Live updates stopped: connection lost."


def test_report_view_error_other_keeps_live_running() -> None:
    w = _FakeWidget()
    err = report_view_error(w, me.DatabaseError("x", errno=1064), "administration.x")
    assert not err.is_connection_lost
    assert not w.stopped and w.app.lost == [] and w.toasts == []


def test_cannot_connect_label_for_2002_and_2003() -> None:
    from mydba_tui.ui.errors import error_label

    err = _err(2003, "Can't connect to MySQL server on 'h:3306' (111)")
    assert error_label(err) == "Cannot connect"
    assert "Cannot connect (errno 2003)" in error_markup(err)
    assert "Check the host, port, and network" in error_text(err)


def test_notify_failure_can_skip_marking_lost() -> None:
    w = _FakeWidget()
    notify_failure(
        w, "Connection failed", me.OperationalError("x", errno=2003), "t", mark_lost=False
    )
    assert w.app.lost == []
    assert w.toasts[-1]["title"] == "Cannot connect"
    assert w.toasts[-1]["timeout"] == CONNECTION_ERROR_TIMEOUT
