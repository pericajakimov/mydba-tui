"""Tests for the application log."""

import logging
from pathlib import Path
from unittest.mock import patch

import pytest

from mydba_tui.logging.app_log import setup_app_logging


@pytest.fixture(autouse=True)
def _clean_logger() -> None:
    """Remove all handlers from the mydba logger before each test."""
    logger = logging.getLogger("mydba")
    for handler in logger.handlers[:]:
        handler.close()
        logger.removeHandler(handler)


def test_setup_creates_log_file(tmp_path: Path) -> None:
    """setup_app_logging should create the log directory and file."""
    log_file = tmp_path / "logs" / "app.log"

    with patch("mydba_tui.logging.app_log.get_app_log_path", return_value=log_file):
        logger = setup_app_logging("DEBUG")
        logger.info("test message")

    for handler in logger.handlers[:]:
        handler.flush()

    assert log_file.exists()
    content = log_file.read_text(encoding="utf-8")
    assert "test message" in content


def test_log_level_is_respected(tmp_path: Path) -> None:
    """Messages below the configured level should not be written."""
    log_file = tmp_path / "logs" / "app.log"

    with patch("mydba_tui.logging.app_log.get_app_log_path", return_value=log_file):
        logger = setup_app_logging("ERROR")
        logger.debug("debug msg")
        logger.info("info msg")
        logger.error("error msg")

    for handler in logger.handlers[:]:
        handler.flush()

    content = log_file.read_text(encoding="utf-8")
    assert "debug msg" not in content
    assert "info msg" not in content
    assert "error msg" in content


def test_log_format_contains_level_and_name(tmp_path: Path) -> None:
    """Log entries should contain the level and logger name."""
    log_file = tmp_path / "logs" / "app.log"

    with patch("mydba_tui.logging.app_log.get_app_log_path", return_value=log_file):
        logger = setup_app_logging("DEBUG")
        logger.warning("something happened")

    for handler in logger.handlers[:]:
        handler.flush()

    content = log_file.read_text(encoding="utf-8")
    assert "[WARNING]" in content
    assert "mydba" in content


def test_no_duplicate_handlers(tmp_path: Path) -> None:
    """Calling setup_app_logging multiple times should not add duplicate handlers."""
    log_file = tmp_path / "logs" / "app.log"

    with patch("mydba_tui.logging.app_log.get_app_log_path", return_value=log_file):
        logger = setup_app_logging("DEBUG")
        handler_count = len(logger.handlers)

        # Call again — should not add another handler
        setup_app_logging("DEBUG")
        assert len(logger.handlers) == handler_count


# --- Handled errors, lifecycle events, and crash hooks -----------------------


def _read(logger: logging.Logger, log_file: Path) -> str:
    for handler in logger.handlers[:]:
        handler.flush()
    return log_file.read_text(encoding="utf-8")


def test_default_setup_level_records_lifecycle_events(tmp_path: Path) -> None:
    """With the default level, lifecycle INFO lines reach app.log.

    Regression guard: the log was empty for months because nothing wrote to it.
    """
    from mydba_tui.config.defaults import DEFAULT_LOG_LEVEL
    from mydba_tui.logging import log_event

    log_file = tmp_path / "logs" / "app.log"
    with patch("mydba_tui.logging.app_log.get_app_log_path", return_value=log_file):
        logger = setup_app_logging(DEFAULT_LOG_LEVEL)
        log_event("Connected: profile=%s", "prod")
    content = _read(logger, log_file)
    assert DEFAULT_LOG_LEVEL == "INFO"
    assert "[INFO] mydba.app: Connected: profile=prod" in content


def test_log_error_known_category_is_warning_without_traceback(tmp_path: Path) -> None:
    from mysql.connector import errors as me

    from mydba_tui.logging import log_error
    from mydba_tui.services.errors import classify

    log_file = tmp_path / "logs" / "app.log"
    with patch("mydba_tui.logging.app_log.get_app_log_path", return_value=log_file):
        logger = setup_app_logging("INFO")
        exc = me.DatabaseError("Access denied; password=hunter2", errno=1227, sqlstate="42000")
        log_error(classify(exc, "administration.locks"), exc)
    content = _read(logger, log_file)
    assert "[WARNING] mydba.errors:" in content
    assert "source=administration.locks category=access_denied errno=1227 sqlstate=42000" in content
    assert "hunter2" not in content
    assert "password=***" in content
    assert "Traceback" not in content


def test_log_error_other_logs_traceback_and_truncates(tmp_path: Path) -> None:
    from mydba_tui.logging import log_error
    from mydba_tui.services.errors import classify

    log_file = tmp_path / "logs" / "app.log"
    with patch("mydba_tui.logging.app_log.get_app_log_path", return_value=log_file):
        logger = setup_app_logging("INFO")
        try:
            raise ValueError("x" * 800 + "\nsecond line")
        except ValueError as exc:
            log_error(classify(exc, "t"), exc)
    content = _read(logger, log_file)
    assert "[ERROR] mydba.errors:" in content
    assert "category=other" in content
    assert "Traceback (most recent call last)" in content
    first_line = next(line for line in content.splitlines() if "category=other" in line)
    assert "…" in first_line and "second line" not in first_line


def test_crash_hooks_log_and_chain(tmp_path: Path) -> None:
    import sys
    import threading

    from mydba_tui.logging import install_crash_hooks

    called: list[str] = []
    saved_sys, saved_thread = sys.excepthook, threading.excepthook
    sys.excepthook = lambda *a: called.append("sys")
    threading.excepthook = lambda a: called.append("thread")
    log_file = tmp_path / "logs" / "app.log"
    try:
        with patch("mydba_tui.logging.app_log.get_app_log_path", return_value=log_file):
            logger = setup_app_logging("INFO")
            install_crash_hooks()

            try:
                raise RuntimeError("main boom")
            except RuntimeError as exc:
                sys.excepthook(type(exc), exc, exc.__traceback__)

            def worker() -> None:
                raise RuntimeError("worker boom")

            thread = threading.Thread(target=worker, name="probe-worker")
            thread.start()
            thread.join()
        content = _read(logger, log_file)
    finally:
        sys.excepthook, threading.excepthook = saved_sys, saved_thread
    assert "main boom" in content and "worker boom" in content
    assert "Uncaught exception in thread probe-worker" in content
    assert called == ["sys", "thread"]
