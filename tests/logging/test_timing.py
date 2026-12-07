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
        assert names <= {"source", "role", "ms", "result", "rows", "statements"}
        assert not names & {"sql", "query", "statement", "params"}


# --- Statement count (remote-connection-speed) ---


def test_load_line_has_the_statement_count(log: tuple[logging.Logger, Path]) -> None:
    """Two statements logged inside a load give ``statements=2``, and no SQL text."""
    from mydba_tui.logging.sql_log import log_sql

    logger, path = log
    with timed("monitoring.tick", "monitoring"):
        log_sql("SELECT secret_column FROM t", 0.01, "monitoring.status")
        log_sql("SHOW GLOBAL VARIABLES", 0.01, "monitoring.variables")
    text = _text(logger, path)
    assert "load ok source=monitoring.tick role=monitoring" in text
    assert "statements=2" in text
    assert "secret_column" not in text


def test_statement_count_is_per_load_and_per_thread(log: tuple[logging.Logger, Path]) -> None:
    """A load counts only its own statements; another thread's do not count."""
    import threading

    from mydba_tui.logging.sql_log import log_sql

    logger, path = log
    log_sql("SELECT 1", 0.0, "test.before")  # outside any load
    with timed("browser.a", "ui"):
        log_sql("SELECT 1", 0.0, "test.a")
        other = threading.Thread(target=lambda: log_sql("SELECT 2", 0.0, "test.other"))
        other.start()
        other.join()
    text = _text(logger, path)
    assert "load ok source=browser.a role=ui rows=- ms=" in text
    assert "statements=1" in text


def test_failed_load_still_reports_statements(log: tuple[logging.Logger, Path]) -> None:
    from mydba_tui.logging.sql_log import log_sql

    logger, path = log
    with pytest.raises(ValueError, match="boom"):
        with timed("administration.locks", "monitoring"):
            log_sql("SELECT 1", 0.0, "administration.locks")
            raise ValueError("boom")
    assert "load error source=administration.locks" in _text(logger, path)
    assert "statements=1" in _text(logger, path)


def test_log_load_without_a_count_keeps_the_old_text(log: tuple[logging.Logger, Path]) -> None:
    logger, path = log
    log_load("administration.locks", "monitoring", ms=900, result="unavailable", rows=None)
    text = _text(logger, path)
    assert "load unavailable source=administration.locks" in text
    assert "statements=" not in text


def test_worker_span_reports_statements(log: tuple[logging.Logger, Path]) -> None:
    from mydba_tui.logging.sql_log import log_sql

    logger, path = log
    with timing.worker_span("profiles.connect"):
        log_sql("SELECT 1", 0.0, "server.detection")
        log_sql("SELECT 2", 0.0, "server.detection")
    assert "worker finish name=profiles.connect" in _text(logger, path)
    assert "statements=2" in _text(logger, path)
