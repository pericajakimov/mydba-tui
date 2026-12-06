"""Safety: SQL text, a password, and connection arguments never reach app.log."""

from collections.abc import Callable
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from mydba_tui.logging import log_event, log_run_start, log_run_stop
from mydba_tui.logging.actions import log_export, log_interval, log_kill, log_live, log_theme
from mydba_tui.logging.nav import LoggedScreen, log_tab_shown, record_nav, reset_nav
from mydba_tui.logging.timing import log_load, timed, worker_span
from mydba_tui.logging.watchdog import StallWatchdog
from mydba_tui.services.processlist import kill_session

SQL = "SELECT secret_column FROM payroll WHERE ssn = '123-45-6789'"
PASSWORD = "hunter2-pass"
CONN_ARG = "host=db.internal.example user=root"


def test_secrets_never_appear_in_the_file(applog: Callable[[], str], tmp_path: Path) -> None:
    # Everything a caller could pass as free text goes through the helpers' text fields.
    with timed("browser.tables", "ui") as t:
        t.rows = 3
    log_load("administration.locks", "monitoring", ms=900, result="unavailable", rows=None)
    with pytest.raises(ValueError):
        with timed("administration.process", "ui"):
            raise ValueError(f"password={PASSWORD} {CONN_ARG}")
    with worker_span("app.connect"):
        pass
    log_kill(7, query_only=True, result="ok")
    log_export(fmt="csv", rows=10, ms=5, path=tmp_path / "out.csv", result="ok")
    log_live("process", "on")
    log_interval("process", 10)
    log_theme("nord", "dracula")
    reset_nav()
    record_nav("push", "monitoring")
    log_tab_shown(MagicMock(), "administration", "tab-locks")
    log_run_start(
        version="1.0",
        settings_path=tmp_path / "settings.yaml",
        theme="nord",
        log_level="DEBUG",
        level_source="cli",
        sql_log=True,
        refresh_interval=5,
        export_format="csv",
    )
    log_run_stop()
    # Event text from a caller that wrongly includes a password is masked by the formatter.
    log_event("connect failed: password=%s", PASSWORD)
    # A kill sends SQL to the server; the statement is not in the app log.
    kill_session(MagicMock(), 99, query_only=False)
    StallWatchdog(label=lambda: "last_screen=x").check(1e9)
    assert LoggedScreen is not None
    text = applog()
    for secret in (SQL, "secret_column", "payroll", PASSWORD, "db.internal.example", "KILL "):
        assert secret not in text, secret
    assert "password=***" in text
