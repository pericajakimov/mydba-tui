"""
Action lines for the application log (kill, export, live updates, theme).

Each helper writes exactly one ``INFO`` line on the ``mydba.action`` logger. No
helper has a parameter for SQL text or row data: a kill is described by session
id and kind, an export by format, row count, duration, and the file path the
user chose.
"""

from __future__ import annotations

import logging
from pathlib import Path

_logger = logging.getLogger("mydba.action")


def log_kill(session_id: int, *, query_only: bool, result: str) -> None:
    """Log a kill: ``Kill: session=12 query_only=true result=ok``. Never the statement."""
    _logger.info(
        "Kill: session=%s query_only=%s result=%s",
        session_id,
        str(query_only).lower(),
        result,
    )


def log_export(*, fmt: str, rows: int | None, ms: float, path: Path | str, result: str) -> None:
    """Log an export: format, row count, duration, target path, and result."""
    _logger.info(
        "Export: format=%s rows=%s ms=%d path=%s result=%s",
        fmt,
        "-" if rows is None else rows,
        round(ms),
        path,
        result,
    )


def log_copy(
    *, view: str, action: str, chars: int, state: str, via: str, ms: float, complete: bool = True
) -> None:
    """Log a copy or a save of copy text: which view, how big, how it was sent.

    Never the text itself. ``action`` is ``copy`` or ``save``; ``via`` lists the
    ways used (``own+osc52+pbcopy``).
    """
    _logger.info(
        "Copy: view=%s action=%s chars=%d state=%s via=%s ms=%d complete=%s",
        view,
        action,
        chars,
        state,
        via,
        round(ms),
        str(complete).lower(),
    )


def log_live(view: str, state: str) -> None:
    """Log live updates switching: ``state`` is ``on``, ``off``, or ``stopped``.

    ``stopped`` means the connection was lost and live updates were switched off.
    """
    _logger.info("Live: view=%s state=%s", view, state)


def log_interval(view: str, seconds: float) -> None:
    """Log a change of the live-update interval."""
    _logger.info("Interval: view=%s seconds=%g", view, seconds)


def log_theme(old: str, new: str) -> None:
    """Log a theme change."""
    _logger.info("Theme changed: from=%s to=%s", old, new)


def log_help_open(*, topic: str, via: str, fallback: str | None = None, ms: float = 0.0) -> None:
    """Log a help page shown: the topic id, how it was reached, and the fallback if any.

    Never the page text. ``via`` is ``f1``, ``home``, ``search``, ``next``, ``previous``,
    ``back``, ``forward``, ``list``, ``related``, ``link`` or ``contents``.
    """
    _logger.info(
        "Help open: topic=%s via=%s fallback=%s ms=%d",
        topic or "home",
        via,
        fallback or "-",
        round(ms),
    )


def log_help_index(*, topics: int, ms: float) -> None:
    """Log that the help search index was built."""
    _logger.info("Help index built: topics=%d ms=%d", topics, round(ms))


def log_help_search(*, query_length: int, hits: int, ms: float) -> None:
    """Log a help search (only the length of the query, never its text)."""
    _logger.debug("Help search: q_len=%d hits=%d ms=%d", query_length, hits, round(ms))


def log_help_error(*, file: str, reason: str) -> None:
    """Log a help file that could not be read (path and reason, never the text)."""
    _logger.warning("Help content error: file=%s reason=%s", file, reason)
