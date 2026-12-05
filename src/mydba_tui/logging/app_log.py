"""
Application log setup.

Configures Python's standard logging for internal application events,
errors, and debug information. The application log never contains SQL
statements — those belong exclusively in the SQL log.
"""

from __future__ import annotations

import logging
import sys
import threading
from pathlib import Path
from types import TracebackType
from typing import TYPE_CHECKING

from mydba_tui.config.paths import get_config_dir

if TYPE_CHECKING:
    from mydba_tui.services.errors import DbError

APP_LOG_FILENAME = "app.log"
"""Default application log filename."""

LOG_FORMAT = "%(asctime)s [%(levelname)s] %(name)s: %(message)s"
"""Log line format."""

LOG_DATE_FORMAT = "%Y-%m-%d %H:%M:%S"
"""Timestamp format for log entries."""


def get_app_log_path() -> Path:
    """Return the path to the application log file.

    Returns:
        Path to app.log inside the logs directory.
    """
    return get_config_dir() / "logs" / APP_LOG_FILENAME


def setup_app_logging(level: str = "INFO") -> logging.Logger:
    """Configure application logging.

    Sets up a file handler that writes to ~/.config/mydba/logs/app.log.
    Creates the logs directory if it does not exist.

    Args:
        level: Log level string (DEBUG, INFO, WARNING, ERROR).

    Returns:
        The root application logger.
    """
    log_path = get_app_log_path()
    log_path.parent.mkdir(parents=True, exist_ok=True)

    logger = logging.getLogger("mydba")
    logger.setLevel(getattr(logging, level.upper(), logging.WARNING))

    # Avoid adding duplicate handlers on repeated calls.
    if not logger.handlers:
        handler = logging.FileHandler(log_path, encoding="utf-8")
        handler.setFormatter(logging.Formatter(LOG_FORMAT, datefmt=LOG_DATE_FORMAT))
        logger.addHandler(handler)

    return logger


# Longest message written to the log for a single error (characters).
_MAX_LOG_MESSAGE = 500


def log_event(message: str, *args: object) -> None:
    """Write an INFO lifecycle line (start, connect, disconnect, reconnect).

    Callers must never pass credentials. Lines go to the ``mydba.app`` logger.
    """
    logging.getLogger("mydba.app").info(message, *args)


def log_error(err: DbError, exc: BaseException | None = None) -> None:
    """Write a handled error to the application log.

    Known categories log at WARNING (``busy`` at INFO, since it is expected
    while a long statement runs). The ``other`` category logs at ERROR with
    the traceback when ``exc`` is given. The message is collapsed to one line,
    stripped of password-like patterns, and truncated.

    Args:
        err: The classified error.
        exc: The original exception (used for the traceback).
    """
    from mydba_tui.services.errors import ErrorCategory, redact

    message = " ".join(redact(err.message).split())
    if len(message) > _MAX_LOG_MESSAGE:
        message = message[: _MAX_LOG_MESSAGE - 1] + "…"
    line = (
        f"source={err.source or '-'} category={err.category.value} "
        f"errno={err.errno if err.errno is not None else '-'} "
        f"sqlstate={err.sqlstate or '-'} message={message}"
    )
    logger = logging.getLogger("mydba.errors")
    if err.category is ErrorCategory.OTHER:
        logger.error(line, exc_info=exc if exc is not None else None)
    elif err.category is ErrorCategory.BUSY:
        # Expected while a long SQL Workspace statement runs; not a fault.
        logger.info(line)
    else:
        logger.warning(line)


def install_crash_hooks() -> None:
    """Log uncaught exceptions (main and worker threads), then chain.

    Replaces ``sys.excepthook`` and ``threading.excepthook`` with versions that
    write the traceback to the ``mydba.crash`` logger before calling the
    previous hook, so the default behavior is unchanged. Safe to call once.
    """
    crash = logging.getLogger("mydba.crash")
    previous_sys = sys.excepthook
    previous_thread = threading.excepthook

    def _sys_hook(
        exc_type: type[BaseException],
        exc: BaseException,
        tb: TracebackType | None,
    ) -> None:
        crash.error("Uncaught exception", exc_info=(exc_type, exc, tb))
        previous_sys(exc_type, exc, tb)

    def _thread_hook(args: threading.ExceptHookArgs) -> None:
        if args.exc_value is not None:
            thread_name = args.thread.name if args.thread else "?"
            crash.error(
                "Uncaught exception in thread %s",
                thread_name,
                exc_info=(args.exc_type, args.exc_value, args.exc_traceback),
            )
        previous_thread(args)

    sys.excepthook = _sys_hook
    threading.excepthook = _thread_hook
