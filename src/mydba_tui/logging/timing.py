"""
Timing helpers for the application log.

``timed`` measures a data load and writes one summary line (with ``statements=N``,
the number of statements the load sent, counted by ``log_sql``): ``DEBUG`` for a fast
``ok`` or ``empty`` load, ``INFO`` when the load is slow, unavailable, or failed.
No helper here accepts SQL text; callers pass the same *source* name they give
to ``log_sql`` so ``app.log`` and ``sql.log`` can be matched by source and time.
"""

from __future__ import annotations

import logging
import time
from collections.abc import Iterator
from contextlib import contextmanager

from mydba_tui.logging.sql_log import statement_count

SLOW_LOAD_MS = 500
"""A load at least this slow is logged at INFO (becomes a setting later)."""

STALL_MS = 250
"""The UI thread counts as stalled after this long without a heartbeat."""

_LOAD_LOGGER = "mydba.load"
_QUIET_RESULTS = frozenset({"ok", "empty", "cancelled"})


def _clock() -> float:
    """Seconds from a monotonic clock (a separate function so tests can patch it)."""
    return time.perf_counter()


class LoadTimer:
    """Result of one timed load; the caller fills in what it learned.

    Attributes:
        rows: Number of rows loaded (a count, never the rows), or ``None``.
        result: ``ok`` (default), ``empty``, ``unavailable``, or ``error``.
    """

    __slots__ = ("result", "rows")

    def __init__(self) -> None:
        self.rows: int | None = None
        self.result: str = "ok"


def log_load(
    source: str,
    role: str = "",
    ms: float = 0.0,
    result: str = "ok",
    rows: int | None = None,
    statements: int | None = None,
) -> None:
    """Write one load summary line.

    ``DEBUG`` for a fast ``ok`` or ``empty`` load; ``INFO`` when ``ms`` is at or
    above ``SLOW_LOAD_MS`` or the result is anything else. The text is only built
    when the line will be written.
    """
    logger = logging.getLogger(_LOAD_LOGGER)
    quiet = result in _QUIET_RESULTS and ms < SLOW_LOAD_MS
    level = logging.DEBUG if quiet else logging.INFO
    if not logger.isEnabledFor(level):
        return
    suffix = "" if statements is None else f" statements={statements}"
    logger.log(
        level,
        "load %s source=%s role=%s rows=%s ms=%d%s",
        result,
        source,
        role or "-",
        "-" if rows is None else rows,
        round(ms),
        suffix,
    )


@contextmanager
def timed(source: str, role: str = "") -> Iterator[LoadTimer]:
    """Time a load and log it (``DEBUG`` start, then the summary line).

    An exception is logged as result ``error`` and re-raised unchanged; the error
    text itself is written by the existing ``log_error``.

    Args:
        source: Source name, the same one passed to ``log_sql``.
        role: Connection role (``workspace``, ``ui``, ``monitoring``) or empty.
    """
    logger = logging.getLogger(_LOAD_LOGGER)
    if logger.isEnabledFor(logging.DEBUG):
        logger.debug("load start source=%s role=%s", source, role or "-")
    timer = LoadTimer()
    started = _clock()
    first = statement_count()
    try:
        yield timer
    except BaseException as exc:
        # An exception may name its own result (a cancelled load is not an error).
        result = str(getattr(exc, "log_result", "error"))
        log_load(
            source,
            role,
            (_clock() - started) * 1000,
            result,
            timer.rows,
            statement_count() - first,
        )
        raise
    result = timer.result
    if result == "ok" and timer.rows == 0:
        result = "empty"
    log_load(
        source,
        role,
        (_clock() - started) * 1000,
        result,
        timer.rows,
        statement_count() - first,
    )


@contextmanager
def worker_span(name: str) -> Iterator[None]:
    """Log a worker's start and finish at ``DEBUG`` (name, thread, duration).

    Free at ``INFO``: one level check, no clock reads, no string building.
    """
    logger = logging.getLogger("mydba.worker")
    if not logger.isEnabledFor(logging.DEBUG):
        yield
        return
    logger.debug("worker start name=%s", name)
    started = _clock()
    first = statement_count()
    try:
        yield
    finally:
        logger.debug(
            "worker finish name=%s ms=%d statements=%d",
            name,
            round((_clock() - started) * 1000),
            statement_count() - first,
        )
