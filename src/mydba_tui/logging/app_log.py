"""
Application log setup.

Configures Python's standard logging for internal application events,
errors, and debug information. The application log never contains SQL
statements — those belong exclusively in the SQL log.
"""

from __future__ import annotations

import atexit
import logging
import platform
import sys
import threading
import time
import uuid
from importlib import metadata
from pathlib import Path
from types import TracebackType
from typing import TYPE_CHECKING

from mydba_tui.config.paths import get_config_dir

if TYPE_CHECKING:
    from mydba_tui.services.errors import DbError

APP_LOG_FILENAME = "app.log"
"""Default application log filename."""

LOG_FORMAT = "%(asctime)s [%(levelname)s] %(run_id)s %(threadName)s %(name)s: %(message)s"
"""Log line format: time, level, run id, thread name, logger, message."""

RUN_ID = uuid.uuid4().hex[:6]
"""Short id of this run; every line carries it so one run can be grepped out."""

LOG_DATE_FORMAT = "%Y-%m-%d %H:%M:%S"
"""Timestamp format for log entries."""


class RunIdFilter(logging.Filter):
    """Add the run id to every record that reaches the handler.

    Attached to the handler (not the logger) so records from every child
    logger (``mydba.app``, ``mydba.load``, ...) get the attribute.
    """

    def filter(self, record: logging.LogRecord) -> bool:
        record.run_id = RUN_ID
        return True


class RedactingFormatter(logging.Formatter):
    """Formatter that masks password-like text in every line, tracebacks included."""

    def format(self, record: logging.LogRecord) -> str:
        from mydba_tui.services.errors import redact

        return redact(super().format(record))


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
    logger = logging.getLogger("mydba")
    logger.setLevel(getattr(logging, level.upper(), logging.WARNING))

    # Avoid adding duplicate handlers on repeated calls.
    if not logger.handlers:
        handler: logging.Handler
        try:
            log_path = get_app_log_path()
            log_path.parent.mkdir(parents=True, exist_ok=True)
            handler = logging.FileHandler(log_path, encoding="utf-8")
        except OSError as exc:
            # Logging must never stop the app: one line on stderr, then no-op.
            print(f"mydba: cannot write the application log ({exc})", file=sys.stderr)
            handler = logging.NullHandler()
        else:
            handler.setFormatter(RedactingFormatter(LOG_FORMAT, datefmt=LOG_DATE_FORMAT))
            handler.addFilter(RunIdFilter())
            # A full disk later must not print tracebacks over the TUI.
            handler.handleError = lambda record: None  # type: ignore[method-assign]
        logger.addHandler(handler)

    return logger


def _version_of(package: str) -> str:
    """Installed version of ``package``, or ``?`` when unknown."""
    try:
        return metadata.version(package)
    except metadata.PackageNotFoundError:
        return "?"


_run_started: float = time.perf_counter()
_run_stopped: bool = False
_stop_lock = threading.Lock()


def log_run_start(
    *,
    version: str,
    settings_path: Path | None,
    theme: str,
    log_level: str,
    level_source: str,
    sql_log: bool,
    refresh_interval: int,
    export_format: str,
) -> None:
    """Write the start block: run id, versions, operating system, and settings.

    Contains no credentials. ``level_source`` is ``cli`` or ``settings``.
    """
    global _run_started, _run_stopped
    _run_started = time.perf_counter()
    _run_stopped = False
    logger = logging.getLogger("mydba.app")
    logger.info("Run start: version=%s run=%s", version, RUN_ID)
    logger.info(
        "Environment: python=%s textual=%s mysql-connector=%s os=%s-%s arch=%s",
        platform.python_version(),
        _version_of("textual"),
        _version_of("mysql-connector-python"),
        platform.system(),
        platform.release(),
        platform.machine(),
    )
    logger.info(
        "Settings: path=%s theme=%s log_level=%s (source=%s) sql_log=%s "
        "refresh_interval=%s export_format=%s",
        settings_path or "-",
        theme,
        log_level,
        level_source,
        str(sql_log).lower(),
        refresh_interval,
        export_format,
    )


def log_run_stop() -> None:
    """Write the stop line with the run duration. Written once per run."""
    global _run_stopped
    with _stop_lock:
        if _run_stopped:
            return
        _run_stopped = True
    logging.getLogger("mydba.app").info(
        "Run stop: run=%s duration_s=%.1f", RUN_ID, time.perf_counter() - _run_started
    )


def register_exit_fallback() -> None:
    """Write the stop line at interpreter exit if the App did not (once)."""
    atexit.register(log_run_stop)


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
