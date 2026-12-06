"""Shared fixtures for the logging tests."""

import logging
from collections.abc import Callable, Iterator
from pathlib import Path
from unittest.mock import patch

import pytest

from mydba_tui.logging.app_log import setup_app_logging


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
