"""Shared test configuration."""

import logging
from collections.abc import Callable, Iterator
from pathlib import Path
from unittest.mock import patch

import pytest

from mydba_tui.logging.app_log import setup_app_logging


@pytest.fixture(autouse=True)
def _isolated_home(
    tmp_path_factory: pytest.TempPathFactory, monkeypatch: pytest.MonkeyPatch
) -> Path:
    """Point HOME at a temporary directory for every test.

    The app writes ``~/.config/mydba/logs/sql.log`` and ``app.log`` (and reads
    settings and profiles) relative to the home directory. Without this, running
    the test suite appends test statements to the developer's real SQL log.
    """
    home = tmp_path_factory.mktemp("home")
    monkeypatch.setenv("HOME", str(home))
    return home


@pytest.fixture(autouse=True)
def _reset_last_used_connection_role() -> None:
    """The SQL log names the connection this thread used last; do not leak it across tests."""
    from mydba_tui.connection import guard

    guard._last_used.role = ""


@pytest.fixture
def applog(tmp_path: Path) -> Iterator[Callable[[], str]]:
    logger = logging.getLogger("mydba")
    for h in logger.handlers[:]:
        h.close()
        logger.removeHandler(h)
    path = tmp_path / "logs" / "app.log"
    with patch("mydba_tui.logging.app_log.get_app_log_path", return_value=path):
        logger = setup_app_logging("DEBUG")

        def read() -> str:
            for h in logger.handlers:
                h.flush()
            return path.read_text(encoding="utf-8")

        yield read
    for h in logger.handlers[:]:
        h.close()
        logger.removeHandler(h)


@pytest.fixture
def ui_thread_queries() -> Iterator[list[str]]:
    """Collect the source of every statement sent on the UI (main) thread.

    Flow tests assert the list is empty: the UI thread never talks to the database.
    """
    from mydba_tui.logging import sql_log

    sources: list[str] = []
    sql_log.ui_thread_query_hook.append(sources.append)
    try:
        yield sources
    finally:
        sql_log.ui_thread_query_hook.remove(sources.append)
