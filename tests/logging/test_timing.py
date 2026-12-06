"""Tests for the load timing helpers."""

import inspect
import logging
from collections.abc import Iterator
from pathlib import Path
from unittest.mock import patch

import pytest

from mydba_tui.logging import timing
from mydba_tui.logging.app_log import setup_app_logging
from mydba_tui.logging.timing import log_load, timed


@pytest.fixture
def log(tmp_path: Path) -> Iterator[tuple[logging.Logger, Path]]:
    logger = logging.getLogger("mydba")
    for handler in logger.handlers[:]:
        handler.close()
        logger.removeHandler(handler)
    log_file = tmp_path / "logs" / "app.log"
    with patch("mydba_tui.logging.app_log.get_app_log_path", return_value=log_file):
        yield setup_app_logging("DEBUG"), log_file
    for handler in logger.handlers[:]:
        handler.close()
        logger.removeHandler(handler)


def _text(logger: logging.Logger, log_file: Path) -> str:
    for handler in logger.handlers:
        handler.flush()
    return log_file.read_text(encoding="utf-8")


def _clock(*values: float) -> Iterator[float]:
    return iter(values)


def test_fast_ok_is_debug_only(log: tuple[logging.Logger, Path]) -> None:
    logger, path = log
    with patch.object(timing, "_clock", side_effect=_clock(10.0, 10.05)):
        with timed("administration.processlist", "monitoring") as t:
            t.rows = 12
    text = _text(logger, path)
    assert "[DEBUG]" in text and "[INFO]" not in text
    assert "load start source=administration.processlist role=monitoring" in text
    assert "load ok source=administration.processlist role=monitoring rows=12 ms=50" in text


def test_fast_ok_writes_nothing_at_info(tmp_path: Path) -> None:
    logger = logging.getLogger("mydba")
    for handler in logger.handlers[:]:
        handler.close()
        logger.removeHandler(handler)
    path = tmp_path / "logs" / "app.log"
    with patch("mydba_tui.logging.app_log.get_app_log_path", return_value=path):
        logger = setup_app_logging("INFO")
        with timed("browser.tables", "ui"):
            pass
        assert "load" not in _text(logger, path)
    for handler in logger.handlers[:]:
        handler.close()
        logger.removeHandler(handler)


def test_slow_load_is_info(log: tuple[logging.Logger, Path]) -> None:
    logger, path = log
    with patch.object(timing, "_clock", side_effect=_clock(0.0, 0.75)):
        with timed("browser.tables", "ui") as t:
            t.rows = 3
    text = _text(logger, path)
    assert "[INFO]" in text and "load ok source=browser.tables role=ui rows=3 ms=750" in text


def test_empty_result_is_named_and_quiet(log: tuple[logging.Logger, Path]) -> None:
    logger, path = log
    with timed("browser.views", "ui") as t:
        t.rows = 0
    text = _text(logger, path)
    assert "load empty source=browser.views" in text and "[INFO]" not in text


def test_unavailable_is_info(log: tuple[logging.Logger, Path]) -> None:
    logger, path = log
    with timed("administration.locks", "monitoring") as t:
        t.result = "unavailable"
    assert "[INFO]" in _text(logger, path)


def test_error_is_info_and_reraised(log: tuple[logging.Logger, Path]) -> None:
    logger, path = log
    with pytest.raises(ValueError, match="boom"):
        with timed("administration.locks", "monitoring"):
            raise ValueError("boom")
    text = _text(logger, path)
    assert "[INFO]" in text and "load error source=administration.locks" in text
    assert "boom" not in text


def test_helpers_take_no_sql_parameter() -> None:
    for fn in (timed, log_load):
        names = set(inspect.signature(fn).parameters)
        assert names <= {"source", "role", "ms", "result", "rows"}
        assert not names & {"sql", "query", "statement", "params"}
