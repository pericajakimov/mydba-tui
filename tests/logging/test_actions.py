"""Action lines: kill, export, live, interval, theme, and settings save."""

from collections.abc import Callable
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from mydba_tui.config.settings import Settings, load_settings, save_settings, settings_changes
from mydba_tui.logging.actions import log_export, log_interval, log_live, log_theme
from mydba_tui.services.processlist import kill_session


def test_kill_logs_session_and_result_never_the_statement(applog: Callable[[], str]) -> None:
    conn = MagicMock()
    kill_session(conn, 42, query_only=True)
    text = applog()
    assert "Kill: session=42 query_only=true result=ok" in text
    assert "KILL" not in text


def test_kill_error_is_logged_and_raised(applog: Callable[[], str]) -> None:
    conn = MagicMock()
    conn.cursor.return_value.execute.side_effect = RuntimeError("unknown thread")
    with pytest.raises(RuntimeError):
        kill_session(conn, 7, query_only=False)
    assert "Kill: session=7 query_only=false result=error" in applog()


def test_workspace_cancel_has_no_kill_line(applog: Callable[[], str]) -> None:
    kill_session(MagicMock(), 5, query_only=True, source="workspace.cancel")
    assert "Kill:" not in applog()


def test_export_live_interval_theme_lines(applog: Callable[[], str]) -> None:
    log_export(fmt="csv", rows=1200, ms=84.4, path=Path("/tmp/out.csv"), result="ok")
    log_live("process", "on")
    log_live("ProcessListView", "stopped")
    log_interval("monitoring", 10)
    log_theme("nord", "dracula")
    text = applog()
    assert "Export: format=csv rows=1200 ms=84 path=/tmp/out.csv result=ok" in text
    assert "Live: view=process state=on" in text
    assert "Live: view=ProcessListView state=stopped" in text
    assert "Interval: view=monitoring seconds=10" in text
    assert "Theme changed: from=nord to=dracula" in text
    assert text.count("[INFO]") == 5


def test_settings_changes_lists_changed_keys_only() -> None:
    old = {"theme": "nord", "refresh_interval": 5}
    assert settings_changes(old, {"theme": "nord", "refresh_interval": 5}) == []
    assert settings_changes(old, {"theme": "dracula", "refresh_interval": 5}) == [
        "theme:nord->dracula"
    ]


def test_save_settings_logs_changes_but_not_when_unchanged(
    tmp_path: Path, applog: Callable[[], str]
) -> None:
    path = tmp_path / "settings.yaml"
    settings = load_settings(path)  # first run: creates the file, then it is known
    save_settings(settings, path)
    before = applog().count("Settings saved")
    save_settings(settings, path)  # nothing changed: no line
    assert applog().count("Settings saved") == before
    save_settings(Settings(theme="nord"), path)
    text = applog()
    assert "Settings saved: path=" in text and "theme:textual-dark->nord" in text
